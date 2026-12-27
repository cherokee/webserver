/* -*- Mode: C; tab-width: 8; indent-tabs-mode: t; c-basic-offset: 8 -*- */

/* Cherokee
 *
 * Authors:
 *      Alvaro Lopez Ortega <alvaro@alobbs.com>
 *
 * Copyright (C) 2001-2014 Alvaro Lopez Ortega
 *
 * This program is free software; you can redistribute it and/or
 * modify it under the terms of version 2 of the GNU General Public
 * License as published by the Free Software Foundation.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA
 * 02110-1301, USA.
 */

#include "common-internal.h"
#include "ocsp.h"
#include "buffer.h"
#include "util.h"

#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <time.h>

#ifdef HAVE_NETDB_H
# include <netdb.h>
#endif
#include <sys/socket.h>
#include <netinet/in.h>

#define ENTRIES "ocsp"

#ifdef HAVE_OPENSSL
# include <openssl/ssl.h>
# include <openssl/asn1.h>
# include <openssl/ocsp.h>
# include <openssl/x509v3.h>
# include <openssl/err.h>
# include <openssl/pem.h>
# if !defined(OPENSSL_NO_TLSEXT) && defined(SSL_CTRL_SET_TLSEXT_STATUS_REQ_CB)
#  define OCSP_ENABLED 1
# endif
#endif

#ifndef OCSP_ENABLED
# define OCSP_ENABLED 0
#endif

/* Refresh policy: a cached response is refreshed at least every
 * OCSP_REFRESH_MAX seconds, earlier when it expires sooner, and never
 * sooner than OCSP_REFRESH_MIN seconds after it was stored.  A failed
 * fetch is retried with an exponential backoff that starts at
 * OCSP_RETRY_SECS and is capped at OCSP_RETRY_MAX.
 */
#define OCSP_RETRY_SECS         10
#define OCSP_RETRY_MAX         300
#define OCSP_REFRESH_MAX      3600
#define OCSP_REFRESH_MIN        10
#define OCSP_VALIDITY_DEFAULT 3600
#define OCSP_TIMESKEW          300

/* The responder host name is resolved at start-up.  A failed fetch
 * makes the address stale; it is resolved again no more often than
 * every OCSP_RESOLVE_RETRY seconds.  getaddrinfo() blocks, so this is
 * the only DNS call the running server can make.
 */
#define OCSP_RESOLVE_RETRY     300

/* Failures of one virtual server are logged at most once per interval. */
#define OCSP_LOG_INTERVAL      300

/* While a fetch is in flight the server loop wakes every
 * OCSP_POLL_MS to advance it; the sockets are nonblocking and are not
 * registered in any poll set.
 */
#define OCSP_POLL_MS           100

#define OCSP_RESPONSE_MAX   (64 * 1024)
#define OCSP_HEADER_MAX     ( 8 * 1024)

#if !OCSP_ENABLED

ret_t
cherokee_ocsp_pool_new (cherokee_ocsp_pool_t **pool)
{
	*pool = NULL;
	return ret_ok;
}

void
cherokee_ocsp_pool_free (cherokee_ocsp_pool_t *pool)
{
	UNUSED (pool);
}

void
cherokee_ocsp_pool_tick (cherokee_ocsp_pool_t *pool)
{
	UNUSED (pool);
}

int
cherokee_ocsp_pool_next_ms (cherokee_ocsp_pool_t *pool)
{
	UNUSED (pool);
	return INT_MAX;
}

ret_t
cherokee_ocsp_new (cherokee_ocsp_pool_t *pool,
                   cherokee_ocsp_t     **ocsp,
                   const char           *name,
                   const char           *cert_file,
                   const char           *responder,
                   cuint_t               timeout)
{
	UNUSED (pool);
	UNUSED (name);
	UNUSED (cert_file);
	UNUSED (responder);
	UNUSED (timeout);

	*ocsp = NULL;
	return ret_error;
}

void
cherokee_ocsp_free (cherokee_ocsp_t *ocsp)
{
	UNUSED (ocsp);
}

int
cherokee_ocsp_status (cherokee_ocsp_t *ocsp,
                      void             *ssl)
{
	UNUSED (ocsp);
	UNUSED (ssl);
	return 0;
}

#else /* OCSP_ENABLED */

typedef enum {
	ocsp_state_idle = 0,
	ocsp_state_connecting,
	ocsp_state_sending,
	ocsp_state_reading
} ocsp_state_t;

struct cherokee_ocsp {
	cherokee_list_t      listed;
	cherokee_boolean_t   in_pool;

	char                *name;
	char                *cert_file;

	/* Responder URL and its parts */
	cherokee_buffer_t    responder;
	cherokee_buffer_t    host;
	cherokee_buffer_t    path;
	cuint_t              port;
	cuint_t              timeout;

	/* Certificate material used to build and verify the response */
	X509                *leaf;
	X509                *issuer;
	STACK_OF(X509)      *chain;
	X509_STORE          *store;
	OCSP_CERTID         *certid;

	/* HTTP POST request, built once */
	cherokee_buffer_t    request;

	/* Cached DER response, read by connection threads */
	CHEROKEE_MUTEX_T    (mutex);
	unsigned char       *staple;
	cuint_t              staple_len;
	time_t               staple_until;

	/* Resolver state */
	struct addrinfo     *addr;
	struct addrinfo     *addr_cur;
	cherokee_boolean_t   addr_stale;
	time_t               addr_retry_at;

	/* Fetch state machine, driven by the server loop only */
	ocsp_state_t         state;
	int                  fd;
	cuint_t              sent;
	cherokee_buffer_t    reply;
	time_t               deadline;
	time_t               next_attempt;

	/* Failure log throttle and retry backoff */
	time_t               log_at;
	cuint_t              failures;
};

struct cherokee_ocsp_pool {
	cherokee_list_t      list;
};

#define OCSP(x) ((cherokee_ocsp_t *)(x))


static void
ocsp_clear_errors (void)
{
	ERR_clear_error ();
}

static void
close_socket (cherokee_ocsp_t *ocsp)
{
	if (ocsp->fd >= 0) {
		close (ocsp->fd);
		ocsp->fd = -1;
	}
}

static void
ocsp_log_failure (cherokee_ocsp_t *ocsp, time_t now, const char *detail)
{
	if (now < ocsp->log_at)
		return;

	LOG_WARNING (CHEROKEE_ERROR_SSL_OCSP_FETCH, ocsp->name, detail);
	ocsp->log_at = now + OCSP_LOG_INTERVAL;
}

static void
fetch_failed (cherokee_ocsp_t *ocsp, time_t now, const char *detail)
{
	cuint_t shift;
	cuint_t delay;

	close_socket (ocsp);
	ocsp->state = ocsp_state_idle;

	shift = (ocsp->failures < 5) ? ocsp->failures : 5;
	delay = (cuint_t) OCSP_RETRY_SECS << shift;
	if (delay > OCSP_RETRY_MAX)
		delay = OCSP_RETRY_MAX;
	if (ocsp->failures < UINT_MAX)
		ocsp->failures++;

	ocsp->next_attempt = now + (time_t) delay;
	ocsp_log_failure (ocsp, now, detail);
}

static void
fetch_failed_errno (cherokee_ocsp_t *ocsp, time_t now, const char *step)
{
	char detail[256];

	snprintf (detail, sizeof (detail), "%s: %s", step, strerror (errno));
	fetch_failed (ocsp, now, detail);
}

/* String helpers
 */

static cherokee_boolean_t
starts_with_ci (const char *str, const char *prefix)
{
	while (*prefix != '\0') {
		if (tolower ((unsigned char) *str) != *prefix)
			return false;
		str++;
		prefix++;
	}
	return true;
}

static cherokee_boolean_t
has_prefix_ci (const char *str, size_t len, const char *prefix)
{
	size_t i;

	for (i = 0; prefix[i] != '\0'; i++) {
		if ((i >= len) ||
		    (tolower ((unsigned char) str[i]) != prefix[i]))
		{
			return false;
		}
	}
	return true;
}

/* Certificate material
 */

static ret_t
load_certificates (cherokee_ocsp_t *ocsp, char *err, size_t err_size)
{
	BIO            *bio;
	X509           *cert;
	STACK_OF(X509) *chain = NULL;
	ret_t           ret   = ret_ok;

	bio = BIO_new_file (ocsp->cert_file, "r");
	if (bio == NULL) {
		snprintf (err, err_size, "cannot open the certificate file '%s'", ocsp->cert_file);
		return ret_error;
	}

	while ((cert = PEM_read_bio_X509 (bio, NULL, NULL, NULL)) != NULL) {
		if (ocsp->leaf == NULL) {
			ocsp->leaf = cert;
			continue;
		}
		if (chain == NULL) {
			chain = sk_X509_new_null ();
			if (chain == NULL) {
				X509_free (cert);
				ret = ret_nomem;
				break;
			}
		}
		if (! sk_X509_push (chain, cert)) {
			X509_free (cert);
			ret = ret_nomem;
			break;
		}
	}

	/* Reaching the end of the file leaves a PEM "no start line" error
	 * in the queue; anything else means a damaged certificate block. */
#ifdef PEM_R_NO_START_LINE
	{
		unsigned long e = ERR_peek_last_error ();
		if ((e != 0) && (ERR_GET_REASON (e) != PEM_R_NO_START_LINE)) {
			if (ret == ret_ok)
				ret = ret_error;
		}
	}
#endif
	ocsp_clear_errors ();
	BIO_free (bio);

	if ((ret != ret_ok) || (ocsp->leaf == NULL)) {
		sk_X509_pop_free (chain, X509_free);
		if (ret == ret_nomem) {
			snprintf (err, err_size, "out of memory reading '%s'", ocsp->cert_file);
		} else if (ocsp->leaf == NULL) {
			snprintf (err, err_size, "no certificate found in '%s'", ocsp->cert_file);
		} else {
			snprintf (err, err_size, "malformed certificate in '%s'", ocsp->cert_file);
		}
		return ret_error;
	}

	ocsp->chain = chain;
	return ret_ok;
}

static ret_t
find_issuer (cherokee_ocsp_t *ocsp)
{
	int             i;
	X509           *iss = NULL;
	X509_STORE_CTX *ctx;

	if (ocsp->chain != NULL) {
		for (i = 0; i < sk_X509_num (ocsp->chain); i++) {
			X509 *cand = sk_X509_value (ocsp->chain, i);

			if (X509_check_issued (cand, ocsp->leaf) == X509_V_OK) {
				iss = cand;
				break;
			}
		}
	}

	if (iss != NULL) {
#if OPENSSL_VERSION_NUMBER >= 0x10002000L
		if (! X509_up_ref (iss))
			return ret_error;
#else
		CRYPTO_add (&iss->references, 1, CRYPTO_LOCK_X509);
#endif
		ocsp->issuer = iss;
		return ret_ok;
	}

	/* The certificate file may hold only the leaf; look for the issuer
	 * among the system trust anchors. */
	if (ocsp->store != NULL) {
		ctx = X509_STORE_CTX_new ();
		if (ctx == NULL)
			return ret_nomem;

		if (X509_STORE_CTX_init (ctx, ocsp->store, ocsp->leaf, ocsp->chain) == 1) {
			if (X509_STORE_CTX_get1_issuer (&iss, ctx, ocsp->leaf) == 1)
				ocsp->issuer = iss;
		}
		X509_STORE_CTX_free (ctx);
		ocsp_clear_errors ();
	}

	return (ocsp->issuer != NULL) ? ret_ok : ret_not_found;
}

static ret_t
aia_ocsp_uri (X509 *leaf, cherokee_buffer_t *uri)
{
	AUTHORITY_INFO_ACCESS *aia;
	ACCESS_DESCRIPTION    *ad;
	const unsigned char   *data;
	int                    i, len;
	ret_t                  ret = ret_not_found;

	aia = X509_get_ext_d2i (leaf, NID_info_access, NULL, NULL);
	if (aia == NULL)
		return ret_not_found;

	for (i = 0; i < sk_ACCESS_DESCRIPTION_num (aia); i++) {
		ad = sk_ACCESS_DESCRIPTION_value (aia, i);
		if ((ad == NULL) || (OBJ_obj2nid (ad->method) != NID_ad_OCSP))
			continue;
		if ((ad->location == NULL) || (ad->location->type != GEN_URI))
			continue;

		if (ad->location->d.uniformResourceIdentifier == NULL)
			continue;
#if defined(LIBRESSL_VERSION_NUMBER) || OPENSSL_VERSION_NUMBER >= 0x10100000L
		data = ASN1_STRING_get0_data (ad->location->d.uniformResourceIdentifier);
		len  = ASN1_STRING_length (ad->location->d.uniformResourceIdentifier);
#else
		data = ad->location->d.uniformResourceIdentifier->data;
		len  = ad->location->d.uniformResourceIdentifier->length;
#endif
		if ((data == NULL) || (len <= 0))
			continue;

		cherokee_buffer_clean (uri);
		if (cherokee_buffer_add (uri, (const char *) data, (size_t) len) == ret_ok)
			ret = ret_ok;
		break;
	}

	AUTHORITY_INFO_ACCESS_free (aia);
	return ret;
}

/* Responder URL handling
 */

static ret_t
parse_port (const char *start, const char *end, cuint_t *port, char *err, size_t err_size)
{
	cuint_t     value = 0;
	const char *p;

	if (start == end) {
		snprintf (err, err_size, "empty port number");
		return ret_error;
	}

	for (p = start; p < end; p++) {
		if ((*p < '0') || (*p > '9')) {
			snprintf (err, err_size, "invalid port number");
			return ret_error;
		}
		value = value * 10 + (cuint_t) (*p - '0');
		if (value > 65535) {
			snprintf (err, err_size, "port number out of range");
			return ret_error;
		}
	}

	if (value == 0) {
		snprintf (err, err_size, "invalid port number");
		return ret_error;
	}

	*port = value;
	return ret_ok;
}

static ret_t
parse_responder (cherokee_buffer_t *responder,
                 cherokee_buffer_t *host,
                 cuint_t           *port,
                 cherokee_buffer_t *path,
                 char              *err,
                 size_t             err_size)
{
	const char *url = responder->buf;
	const char *host_start, *host_end, *path_start;
	const char *p, *colon, *close;
	cuint_t     port_num = 80;

	if (starts_with_ci (url, "https://")) {
		snprintf (err, err_size, "https OCSP responders are not supported, configure an http:// URL");
		return ret_error;
	}
	if (! starts_with_ci (url, "http://")) {
		snprintf (err, err_size, "the OCSP responder URL must start with http://");
		return ret_error;
	}

	for (p = url; *p != '\0'; p++) {
		if (((unsigned char) *p <= ' ') || ((unsigned char) *p == 0x7f)) {
			snprintf (err, err_size, "the OCSP responder URL contains whitespace or control characters");
			return ret_error;
		}
	}

	host_start = url + 7;
	path_start = strchr (host_start, '/');
	host_end   = (path_start != NULL) ? path_start : url + responder->len;

	if (host_start == host_end) {
		snprintf (err, err_size, "the OCSP responder URL has no host name");
		return ret_error;
	}
	if (memchr (host_start, '@', (size_t) (host_end - host_start)) != NULL) {
		snprintf (err, err_size, "credentials in the OCSP responder URL are not supported");
		return ret_error;
	}

	cherokee_buffer_clean (host);

	if (*host_start == '[') {
		close = memchr (host_start, ']', (size_t) (host_end - host_start));
		if (close == NULL) {
			snprintf (err, err_size, "unterminated IPv6 address in the OCSP responder URL");
			return ret_error;
		}
		if (cherokee_buffer_add (host, host_start + 1, (size_t) (close - host_start - 1)) != ret_ok) {
			snprintf (err, err_size, "out of memory");
			return ret_error;
		}
		if (close + 1 < host_end) {
			if (close[1] != ':') {
				snprintf (err, err_size, "unexpected text after the IPv6 address");
				return ret_error;
			}
			if (parse_port (close + 2, host_end, &port_num, err, err_size) != ret_ok)
				return ret_error;
		}
	} else {
		colon = memchr (host_start, ':', (size_t) (host_end - host_start));
		if (colon != NULL) {
			if (parse_port (colon + 1, host_end, &port_num, err, err_size) != ret_ok)
				return ret_error;
			host_end = colon;
		}
		if (host_start == host_end) {
			snprintf (err, err_size, "the OCSP responder URL has no host name");
			return ret_error;
		}
		if (cherokee_buffer_add (host, host_start, (size_t) (host_end - host_start)) != ret_ok) {
			snprintf (err, err_size, "out of memory");
			return ret_error;
		}
	}

	if (cherokee_buffer_is_empty (host)) {
		snprintf (err, err_size, "the OCSP responder URL has no host name");
		return ret_error;
	}

	cherokee_buffer_clean (path);
	if (path_start == NULL) {
		if (cherokee_buffer_add_char (path, '/') != ret_ok) {
			snprintf (err, err_size, "out of memory");
			return ret_error;
		}
	} else {
		if (cherokee_buffer_add (path, path_start, responder->len - (size_t) (path_start - url)) != ret_ok) {
			snprintf (err, err_size, "out of memory");
			return ret_error;
		}
	}

	*port = port_num;
	return ret_ok;
}

/* OCSP request
 */

static ret_t
build_request (cherokee_ocsp_t *ocsp, char *err, size_t err_size)
{
	OCSP_REQUEST  *req;
	OCSP_CERTID   *cid;
	unsigned char *der     = NULL;
	unsigned char *p       = NULL;
	int            der_len;

	ocsp->certid = OCSP_cert_to_id (NULL, ocsp->leaf, ocsp->issuer);
	if (ocsp->certid == NULL) {
		ocsp_clear_errors ();
		snprintf (err, err_size, "cannot build the OCSP certificate ID");
		return ret_error;
	}

	req = OCSP_REQUEST_new ();
	if (req == NULL) {
		snprintf (err, err_size, "out of memory");
		return ret_error;
	}

	cid = OCSP_cert_to_id (NULL, ocsp->leaf, ocsp->issuer);
	if ((cid == NULL) || (! OCSP_request_add0_id (req, cid))) {
		if (cid != NULL)
			OCSP_CERTID_free (cid);
		OCSP_REQUEST_free (req);
		ocsp_clear_errors ();
		snprintf (err, err_size, "cannot build the OCSP request");
		return ret_error;
	}

	der_len = i2d_OCSP_REQUEST (req, NULL);
	if (der_len <= 0) {
		OCSP_REQUEST_free (req);
		ocsp_clear_errors ();
		snprintf (err, err_size, "cannot encode the OCSP request");
		return ret_error;
	}

	der = OPENSSL_malloc ((size_t) der_len);
	if (der == NULL) {
		OCSP_REQUEST_free (req);
		snprintf (err, err_size, "out of memory");
		return ret_error;
	}

	p = der;
	der_len = i2d_OCSP_REQUEST (req, &p);
	OCSP_REQUEST_free (req);
	if (der_len <= 0) {
		OPENSSL_free (der);
		ocsp_clear_errors ();
		snprintf (err, err_size, "cannot encode the OCSP request");
		return ret_error;
	}

	cherokee_buffer_clean (&ocsp->request);

	if (cherokee_buffer_add_va (&ocsp->request, "POST %s HTTP/1.0\r\n", ocsp->path.buf) != ret_ok ||
	    ((ocsp->port == 80) ?
	     cherokee_buffer_add_va (&ocsp->request, "Host: %s\r\n", ocsp->host.buf) :
	     cherokee_buffer_add_va (&ocsp->request, "Host: %s:%d\r\n", ocsp->host.buf, (int) ocsp->port)) != ret_ok ||
	    cherokee_buffer_add_str (&ocsp->request, "Content-Type: application/ocsp-request\r\n") != ret_ok ||
	    cherokee_buffer_add_va (&ocsp->request, "Content-Length: %d\r\n", der_len) != ret_ok ||
	    cherokee_buffer_add_str (&ocsp->request, "Connection: close\r\n\r\n") != ret_ok ||
	    cherokee_buffer_add (&ocsp->request, (const char *) der, (size_t) der_len) != ret_ok)
	{
		OPENSSL_free (der);
		snprintf (err, err_size, "out of memory");
		return ret_error;
	}

	OPENSSL_free (der);
	return ret_ok;
}

/* Response verification
 */

static cherokee_boolean_t
verify_response (cherokee_ocsp_t *ocsp, OCSP_BASICRESP *basic)
{
	int re;

	/* The system trust store validates the response signer up to its
	 * root when the chain is trusted there. */
	re = OCSP_basic_verify (basic, ocsp->chain, ocsp->store, 0);
	if (re == 1)
		return true;

	ocsp_clear_errors ();

	/* The chain served to clients is trusted as well: the responder
	 * must chain up to the CA that issued the server certificate. */
#ifdef OCSP_TRUSTOTHER
	re = OCSP_basic_verify (basic, ocsp->chain, ocsp->store, OCSP_TRUSTOTHER);
	if (re == 1)
		return true;
#endif

	ocsp_clear_errors ();
	return false;
}

static time_t
asn1_time_to_time (const ASN1_TIME *t, time_t now)
{
	ASN1_TIME *now_asn;
	int        days = 0;
	int        secs = 0;

	now_asn = ASN1_TIME_set (NULL, now);
	if (now_asn == NULL)
		return 0;

	if (! ASN1_TIME_diff (&days, &secs, now_asn, t)) {
		ASN1_TIME_free (now_asn);
		ocsp_clear_errors ();
		return 0;
	}

	ASN1_TIME_free (now_asn);
	return now + (time_t) days * 86400 + (time_t) secs;
}

static time_t
schedule_refresh (time_t now, time_t until)
{
	time_t next = now + OCSP_REFRESH_MAX;
	time_t span = until - now;
	time_t margin;

	if (span <= 0)
		return now + OCSP_RETRY_SECS;

	/* Refresh ahead of expiry: halfway through the validity window,
	 * but never more than an hour before it ends. */
	margin = span / 2;
	if (margin > OCSP_REFRESH_MAX)
		margin = OCSP_REFRESH_MAX;
	if (until - margin < next)
		next = until - margin;

	if (next < now + OCSP_REFRESH_MIN)
		next = now + OCSP_REFRESH_MIN;

	return next;
}

static ret_t
process_response (cherokee_ocsp_t *ocsp,
                  const unsigned char *der,
                  cuint_t              len,
                  time_t               now,
                  char                *err,
                  size_t               err_size)
{
	const unsigned char   *p = der;
	OCSP_RESPONSE         *resp;
	OCSP_BASICRESP        *basic;
	ASN1_GENERALIZEDTIME  *thisupd = NULL;
	ASN1_GENERALIZEDTIME  *nextupd = NULL;
	int                    status  = V_OCSP_CERTSTATUS_UNKNOWN;
	int                    reason  = 0;
	ASN1_GENERALIZEDTIME  *revtime = NULL;
	time_t                 until;
	unsigned char         *staple;

	if (len == 0) {
		snprintf (err, err_size, "empty OCSP response");
		return ret_error;
	}
	if (len > OCSP_RESPONSE_MAX) {
		snprintf (err, err_size, "OCSP response too large");
		return ret_error;
	}

	resp = d2i_OCSP_RESPONSE (NULL, &p, (int) len);
	if (resp == NULL) {
		ocsp_clear_errors ();
		snprintf (err, err_size, "malformed OCSP response");
		return ret_error;
	}

	if (OCSP_response_status (resp) != OCSP_RESPONSE_STATUS_SUCCESSFUL) {
		snprintf (err, err_size, "the responder answered with status %d",
		          (int) OCSP_response_status (resp));
		OCSP_RESPONSE_free (resp);
		return ret_error;
	}

	basic = OCSP_response_get1_basic (resp);
	OCSP_RESPONSE_free (resp);
	if (basic == NULL) {
		ocsp_clear_errors ();
		snprintf (err, err_size, "the OCSP response carries no basic response");
		return ret_error;
	}

	if (! verify_response (ocsp, basic)) {
		OCSP_BASICRESP_free (basic);
		snprintf (err, err_size, "the OCSP response signature could not be verified");
		return ret_error;
	}

	if (! OCSP_resp_find_status (basic, ocsp->certid, &status, &reason,
	                             &revtime, &thisupd, &nextupd))
	{
		OCSP_BASICRESP_free (basic);
		ocsp_clear_errors ();
		snprintf (err, err_size, "the OCSP response does not cover this certificate");
		return ret_error;
	}

	if (! OCSP_check_validity (thisupd, nextupd, OCSP_TIMESKEW, -1)) {
		OCSP_BASICRESP_free (basic);
		ocsp_clear_errors ();
		snprintf (err, err_size, "the OCSP response is expired or not yet valid");
		return ret_error;
	}

	until = (nextupd != NULL) ? asn1_time_to_time (nextupd, now) : 0;
	if (until <= now)
		until = now + OCSP_VALIDITY_DEFAULT;

	staple = malloc ((size_t) len);
	if (staple == NULL) {
		OCSP_BASICRESP_free (basic);
		snprintf (err, err_size, "out of memory");
		return ret_error;
	}
	memcpy (staple, der, len);

	if (status == V_OCSP_CERTSTATUS_REVOKED) {
		LOG_WARNING (CHEROKEE_ERROR_SSL_OCSP_REVOKED, ocsp->name);
	}

	CHEROKEE_MUTEX_LOCK (&ocsp->mutex);
	free (ocsp->staple);
	ocsp->staple       = staple;
	ocsp->staple_len   = len;
	ocsp->staple_until = until;
	CHEROKEE_MUTEX_UNLOCK (&ocsp->mutex);

	OCSP_BASICRESP_free (basic);

	ocsp->failures     = 0;
	ocsp->next_attempt = schedule_refresh (now, until);
	TRACE (ENTRIES, "OCSP '%s': staple updated, next refresh in %d s\n",
	       ocsp->name, (int) (ocsp->next_attempt - now));
	return ret_ok;
}

/* HTTP response framing
 */

/* Inspect the buffered HTTP response.  Returns 1 when the whole body is
 * available (body_off and body_len point at it), 0 when more bytes are
 * needed and -1 on an error.
 */
static int
http_complete (cherokee_buffer_t *reply,
               cherokee_boolean_t eof,
               cuint_t           *body_off,
               cuint_t           *body_len,
               char              *err,
               size_t             err_size)
{
	const char *buf = reply->buf;
	cuint_t     len = reply->len;
	cuint_t     i, head_len = 0, first_line_len;
	cuint_t     available;
	const char *first_end, *p, *line_end;
	long        content_length = -1;

	for (i = 0; i + 3 < len; i++) {
		if ((buf[i] == '\r') && (buf[i+1] == '\n') &&
		    (buf[i+2] == '\r') && (buf[i+3] == '\n'))
		{
			head_len = i + 4;
			break;
		}
	}

	if (head_len == 0) {
		if (len > OCSP_HEADER_MAX) {
			snprintf (err, err_size, "HTTP response header too large");
			return -1;
		}
		if (eof) {
			snprintf (err, err_size, "incomplete HTTP response");
			return -1;
		}
		return 0;
	}

	if (head_len > OCSP_HEADER_MAX) {
		snprintf (err, err_size, "HTTP response header too large");
		return -1;
	}

	/* Status line: HTTP/x.y 200 ... */
	first_end = memchr (buf, '\n', head_len);
	if ((first_end == NULL) || ((cuint_t) (first_end - buf) < 12) ||
	    (strncmp (buf, "HTTP/", 5) != 0))
	{
		snprintf (err, err_size, "malformed HTTP response");
		return -1;
	}

	first_line_len = (cuint_t) (first_end - buf);
	for (i = 0; (i < first_line_len) && (buf[i] != ' '); i++)
		;
	if ((i + 4 > first_line_len) ||
	    (memcmp (buf + i + 1, "200", 3) != 0) ||
	    ((i + 4 < first_line_len) &&
	     (buf[i + 4] != ' ') && (buf[i + 4] != '\r')))
	{
		snprintf (err, err_size, "unexpected HTTP status '%.*s'",
		          (int) (first_line_len < 40 ? first_line_len : 40), buf);
		return -1;
	}

	/* Headers */
	p = first_end + 1;
	while (p < buf + head_len) {
		cuint_t line_len;

		line_end = memchr (p, '\n', (size_t) ((buf + head_len) - p));
		if (line_end == NULL)
			break;

		line_len = (cuint_t) (line_end - p);
		if ((line_len > 0) && (p[line_len - 1] == '\r'))
			line_len--;

		if (has_prefix_ci (p, line_len, "Transfer-Encoding:")) {
			snprintf (err, err_size, "chunked HTTP responses are not supported");
			return -1;
		}

		if (has_prefix_ci (p, line_len, "Content-Length:")) {
			const char *v     = p + 15;
			const char *vend  = p + line_len;
			const char *first;
			long        value = 0;

			while ((v < vend) && ((*v == ' ') || (*v == '\t')))
				v++;

			first = v;
			while ((v < vend) && (*v >= '0') && (*v <= '9')) {
				value = value * 10 + (*v - '0');
				if (value > OCSP_RESPONSE_MAX) {
					snprintf (err, err_size, "OCSP response too large");
					return -1;
				}
				v++;
			}
			if ((v == first) || ((v < vend) && (*v != ' ') && (*v != '\t'))) {
				snprintf (err, err_size, "invalid Content-Length header");
				return -1;
			}
			content_length = value;
		}

		p = line_end + 1;
	}

	available = len - head_len;

	if (content_length >= 0) {
		if (available < (cuint_t) content_length) {
			if (eof) {
				snprintf (err, err_size, "truncated OCSP response");
				return -1;
			}
			return 0;
		}
		*body_off = head_len;
		*body_len = (cuint_t) content_length;
		return 1;
	}

	/* Without Content-Length the body ends with the connection. */
	if (! eof) {
		if (available > OCSP_RESPONSE_MAX) {
			snprintf (err, err_size, "OCSP response too large");
			return -1;
		}
		return 0;
	}

	if (available == 0) {
		snprintf (err, err_size, "empty OCSP response");
		return -1;
	}
	if (available > OCSP_RESPONSE_MAX) {
		snprintf (err, err_size, "OCSP response too large");
		return -1;
	}

	*body_off = head_len;
	*body_len = available;
	return 1;
}

/* Network
 */

static ret_t
resolve_addr (cherokee_ocsp_t *ocsp, time_t now)
{
	struct addrinfo *addr = NULL;
	struct addrinfo *ai;
	ret_t            ret;

	if (ocsp->addr != NULL) {
		freeaddrinfo (ocsp->addr);
		ocsp->addr = NULL;
	}
	ocsp->addr_cur = NULL;

	ret = cherokee_gethostbyname (&ocsp->host, &addr);
	if ((ret != ret_ok) || (addr == NULL)) {
		ocsp->addr_retry_at = now + OCSP_RESOLVE_RETRY;
		return ret_error;
	}

	for (ai = addr; ai != NULL; ai = ai->ai_next) {
		if ((ai->ai_family == AF_INET) &&
		    (ai->ai_addrlen >= sizeof (struct sockaddr_in)))
		{
			((struct sockaddr_in *) ai->ai_addr)->sin_port =
				htons ((uint16_t) ocsp->port);
		} else if ((ai->ai_family == AF_INET6) &&
		           (ai->ai_addrlen >= sizeof (struct sockaddr_in6)))
		{
			((struct sockaddr_in6 *) ai->ai_addr)->sin6_port =
				htons ((uint16_t) ocsp->port);
		}
	}

	ocsp->addr       = addr;
	ocsp->addr_cur   = addr;
	ocsp->addr_stale = false;
	return ret_ok;
}

static void
mark_addr_stale (cherokee_ocsp_t *ocsp, time_t now)
{
	ocsp->addr_stale    = true;
	ocsp->addr_retry_at = now + OCSP_RESOLVE_RETRY;
	ocsp->addr_cur      = NULL;
}

static void
start_fetch (cherokee_ocsp_t *ocsp, time_t now)
{
	struct addrinfo *ai;
	char             detail[256];
	int              fd, re, saved = 0;

	if (((ocsp->addr == NULL) || ocsp->addr_stale) &&
	    (now >= ocsp->addr_retry_at))
	{
		if (resolve_addr (ocsp, now) != ret_ok) {
			snprintf (detail, sizeof (detail),
			          "could not resolve the responder host name '%s'",
			          ocsp->host.buf);
			fetch_failed (ocsp, now, detail);
			return;
		}
	}

	if (ocsp->addr == NULL) {
		snprintf (detail, sizeof (detail),
		          "could not resolve the responder host name '%s'",
		          ocsp->host.buf);
		fetch_failed (ocsp, now, detail);
		return;
	}

	for (ai = (ocsp->addr_cur != NULL) ? ocsp->addr_cur : ocsp->addr;
	     ai != NULL; ai = ai->ai_next)
	{
		fd = socket (ai->ai_family, ai->ai_socktype, ai->ai_protocol);
		if (fd < 0) {
			saved = errno;
			continue;
		}

		fcntl (fd, F_SETFD, FD_CLOEXEC);
		cherokee_fd_set_nonblocking (fd, true);

		re = connect (fd, ai->ai_addr, ai->ai_addrlen);
		if (re == 0) {
			ocsp->fd       = fd;
			ocsp->state    = ocsp_state_sending;
			ocsp->addr_cur = ai;
			break;
		}
		if ((errno == EINPROGRESS) || (errno == EINTR)) {
			ocsp->fd       = fd;
			ocsp->state    = ocsp_state_connecting;
			ocsp->addr_cur = ai;
			break;
		}

		saved = errno;
		close (fd);
	}

	if (ocsp->state == ocsp_state_idle) {
		mark_addr_stale (ocsp, now);
		if (saved != 0) {
			errno = saved;
			fetch_failed_errno (ocsp, now, "connection failed");
		} else {
			snprintf (detail, sizeof (detail),
			          "no usable address for '%s'", ocsp->host.buf);
			fetch_failed (ocsp, now, detail);
		}
		return;
	}

	ocsp->sent = 0;
	cherokee_buffer_clean (&ocsp->reply);
	ocsp->deadline = now + (time_t) ocsp->timeout;
	TRACE (ENTRIES, "OCSP '%s': connecting to %s:%d\n",
	       ocsp->name, ocsp->host.buf, (int) ocsp->port);
}

static void
tick_connecting (cherokee_ocsp_t *ocsp, time_t now)
{
	int       so_error = 0;
	socklen_t so_len   = sizeof (so_error);

	if (getsockopt (ocsp->fd, SOL_SOCKET, SO_ERROR, &so_error, &so_len) != 0)
		so_error = errno;

	if (so_error == 0) {
		ocsp->state = ocsp_state_sending;
		return;
	}
	if ((so_error == EINPROGRESS) || (so_error == EALREADY))
		return;

	errno = so_error;
	close_socket (ocsp);
	errno = so_error;

	if ((ocsp->addr_cur != NULL) && (ocsp->addr_cur->ai_next != NULL)) {
		/* Try the next address right away. */
		ocsp->addr_cur     = ocsp->addr_cur->ai_next;
		ocsp->state        = ocsp_state_idle;
		ocsp->next_attempt = now;
		return;
	}

	mark_addr_stale (ocsp, now);
	fetch_failed_errno (ocsp, now, "connection failed");
}

static void
tick_sending (cherokee_ocsp_t *ocsp, time_t now)
{
	ssize_t re;

	while (ocsp->sent < ocsp->request.len) {
		re = send (ocsp->fd, ocsp->request.buf + ocsp->sent,
		           (size_t) (ocsp->request.len - ocsp->sent), 0);
		if (re > 0) {
			ocsp->sent += (cuint_t) re;
			continue;
		}
		if ((re < 0) && (errno == EINTR))
			continue;
		if ((re < 0) && ((errno == EAGAIN) || (errno == EWOULDBLOCK)))
			return;

		fetch_failed_errno (ocsp, now, "send failed");
		return;
	}

	ocsp->state = ocsp_state_reading;
}

static void
tick_reading (cherokee_ocsp_t *ocsp, time_t now)
{
	char               buf[2048];
	char               err[256];
	cuint_t            body_off = 0, body_len = 0;
	ssize_t            nread;
	int                re;
	cherokee_boolean_t eof = false;

	while (true) {
		nread = recv (ocsp->fd, buf, sizeof (buf), 0);
		if (nread > 0) {
			if (cherokee_buffer_add (&ocsp->reply, buf, (size_t) nread) != ret_ok) {
				fetch_failed (ocsp, now, "out of memory");
				return;
			}
			if (ocsp->reply.len > OCSP_HEADER_MAX + OCSP_RESPONSE_MAX) {
				fetch_failed (ocsp, now, "OCSP response too large");
				return;
			}
			continue;
		}
		if (nread == 0) {
			eof = true;
			break;
		}
		if (errno == EINTR)
			continue;
		if ((errno == EAGAIN) || (errno == EWOULDBLOCK))
			break;

		fetch_failed_errno (ocsp, now, "read failed");
		return;
	}

	re = http_complete (&ocsp->reply, eof, &body_off, &body_len, err, sizeof (err));
	if (re == 0)
		return;
	if (re < 0) {
		fetch_failed (ocsp, now, err);
		return;
	}

	if (process_response (ocsp,
	                      (const unsigned char *) ocsp->reply.buf + body_off,
	                      body_len, now, err, sizeof (err)) != ret_ok)
	{
		fetch_failed (ocsp, now, err);
		return;
	}

	close_socket (ocsp);
	ocsp->state = ocsp_state_idle;
}

static void
ocsp_tick_one (cherokee_ocsp_t *ocsp, time_t now)
{
	if (ocsp->state == ocsp_state_idle) {
		if (now < ocsp->next_attempt)
			return;
		start_fetch (ocsp, now);
		return;
	}

	if (now >= ocsp->deadline) {
		fetch_failed (ocsp, now, "request timed out");
		return;
	}

	switch (ocsp->state) {
	case ocsp_state_connecting:
		tick_connecting (ocsp, now);
		break;
	case ocsp_state_sending:
		tick_sending (ocsp, now);
		break;
	case ocsp_state_reading:
		tick_reading (ocsp, now);
		break;
	default:
		SHOULDNT_HAPPEN;
		break;
	}
}

/* Public interface
 */

ret_t
cherokee_ocsp_pool_new (cherokee_ocsp_pool_t **pool)
{
	cherokee_ocsp_pool_t *n;

	n = calloc (1, sizeof (cherokee_ocsp_pool_t));
	if (n == NULL)
		return ret_nomem;

	INIT_LIST_HEAD (&n->list);
	*pool = n;
	return ret_ok;
}

void
cherokee_ocsp_pool_free (cherokee_ocsp_pool_t *pool)
{
	if (pool == NULL)
		return;

	if (! cherokee_list_empty (&pool->list))
		SHOULDNT_HAPPEN;

	free (pool);
}

void
cherokee_ocsp_pool_tick (cherokee_ocsp_pool_t *pool)
{
	cherokee_list_t *i;
	time_t           now;

	if ((pool == NULL) || (cherokee_list_empty (&pool->list)))
		return;

	now = time (NULL);
	list_for_each (i, &pool->list) {
		ocsp_tick_one (OCSP(list_entry (i, cherokee_ocsp_t, listed)), now);
	}
}

int
cherokee_ocsp_pool_next_ms (cherokee_ocsp_pool_t *pool)
{
	cherokee_list_t *i;
	int              next = INT_MAX;
	time_t           now;
	cullong_t        ms;

	if ((pool == NULL) || (cherokee_list_empty (&pool->list)))
		return INT_MAX;

	now = time (NULL);
	list_for_each (i, &pool->list) {
		cherokee_ocsp_t *ocsp = OCSP(list_entry (i, cherokee_ocsp_t, listed));

		if (ocsp->state == ocsp_state_idle) {
			if (ocsp->next_attempt <= now)
				return 0;
			ms = (cullong_t) (ocsp->next_attempt - now) * 1000ULL;
		} else {
			ms = OCSP_POLL_MS;
		}

		if (ms < (cullong_t) next)
			next = (int) ms;
	}

	return next;
}

ret_t
cherokee_ocsp_new (cherokee_ocsp_pool_t *pool,
                   cherokee_ocsp_t     **ocsp,
                   const char           *name,
                   const char           *cert_file,
                   const char           *responder,
                   cuint_t               timeout)
{
	char             err[256];

	CHEROKEE_CNEW_STRUCT (1, n, ocsp);

	INIT_LIST_HEAD (&n->listed);
	n->state   = ocsp_state_idle;
	n->fd      = -1;
	n->timeout = (timeout > 0) ? timeout : CHEROKEE_OCSP_TIMEOUT_DEFAULT;

	cherokee_buffer_init (&n->responder);
	cherokee_buffer_init (&n->host);
	cherokee_buffer_init (&n->path);
	cherokee_buffer_init (&n->request);
	cherokee_buffer_init (&n->reply);
	CHEROKEE_MUTEX_INIT (&n->mutex, CHEROKEE_MUTEX_FAST);

	n->name      = strdup ((name != NULL) ? name : "-");
	n->cert_file = strdup ((cert_file != NULL) ? cert_file : "");
	if ((n->name == NULL) || (n->cert_file == NULL)) {
		snprintf (err, sizeof (err), "out of memory");
		goto error;
	}

	if (load_certificates (n, err, sizeof (err)) != ret_ok)
		goto error;

	n->store = X509_STORE_new ();
	if (n->store == NULL) {
		snprintf (err, sizeof (err), "out of memory");
		goto error;
	}
	X509_STORE_set_default_paths (n->store);
	ocsp_clear_errors ();

	if (find_issuer (n) != ret_ok) {
		snprintf (err, sizeof (err),
		          "the issuer of '%s' was not found in the certificate chain",
		          n->cert_file);
		goto error;
	}

	if ((responder != NULL) && (responder[0] != '\0')) {
		if (cherokee_buffer_add (&n->responder, responder, strlen (responder)) != ret_ok) {
			snprintf (err, sizeof (err), "out of memory");
			goto error;
		}
	} else if (aia_ocsp_uri (n->leaf, &n->responder) != ret_ok) {
		snprintf (err, sizeof (err),
		          "no ssl_ocsp_responder is configured and the certificate has no OCSP URI");
		goto error;
	}

	if (parse_responder (&n->responder, &n->host, &n->port, &n->path,
	                     err, sizeof (err)) != ret_ok)
	{
		goto error;
	}

	if (build_request (n, err, sizeof (err)) != ret_ok)
		goto error;

	/* Resolve the responder once while the process still has network
	 * access, normally before any chroot.  A failure here is retried
	 * by the refresh loop with the same throttle. */
	resolve_addr (n, time (NULL));

	cherokee_list_add (&n->listed, &pool->list);
	n->in_pool = true;
	*ocsp = n;
	return ret_ok;

error:
	LOG_ERROR (CHEROKEE_ERROR_SSL_OCSP_CONFIG,
	           (name != NULL) ? name : "-", err);
	cherokee_ocsp_free (n);
	return ret_error;
}

void
cherokee_ocsp_free (cherokee_ocsp_t *ocsp)
{
	if (ocsp == NULL)
		return;

	if (ocsp->in_pool) {
		cherokee_list_del (&ocsp->listed);
		ocsp->in_pool = false;
	}

	close_socket (ocsp);

	if (ocsp->addr != NULL)
		freeaddrinfo (ocsp->addr);

	free (ocsp->staple);
	free (ocsp->name);
	free (ocsp->cert_file);

	if (ocsp->certid != NULL)
		OCSP_CERTID_free (ocsp->certid);
	if (ocsp->issuer != NULL)
		X509_free (ocsp->issuer);
	if (ocsp->leaf != NULL)
		X509_free (ocsp->leaf);
	if (ocsp->chain != NULL)
		sk_X509_pop_free (ocsp->chain, X509_free);
	if (ocsp->store != NULL)
		X509_STORE_free (ocsp->store);

	cherokee_buffer_mrproper (&ocsp->responder);
	cherokee_buffer_mrproper (&ocsp->host);
	cherokee_buffer_mrproper (&ocsp->path);
	cherokee_buffer_mrproper (&ocsp->request);
	cherokee_buffer_mrproper (&ocsp->reply);

	CHEROKEE_MUTEX_DESTROY (&ocsp->mutex);
	free (ocsp);
}

int
cherokee_ocsp_status (cherokee_ocsp_t *ocsp, void *ssl_)
{
	SSL           *ssl = (SSL *) ssl_;
	unsigned char *copy;
	cuint_t        len;
	time_t         now;

	if ((ocsp == NULL) || (ssl == NULL))
		return SSL_TLSEXT_ERR_NOACK;

	now  = time (NULL);
	copy = NULL;
	len  = 0;

	CHEROKEE_MUTEX_LOCK (&ocsp->mutex);

	if ((ocsp->staple != NULL) && (now < ocsp->staple_until)) {
		len  = ocsp->staple_len;
		copy = OPENSSL_malloc ((size_t) len);
		if (copy != NULL)
			memcpy (copy, ocsp->staple, (size_t) len);
	}

	CHEROKEE_MUTEX_UNLOCK (&ocsp->mutex);

	if (copy == NULL)
		return SSL_TLSEXT_ERR_NOACK;

	/* SSL_set_tlsext_status_ocsp_resp() takes ownership of the buffer
	 * in every OpenSSL version and frees it with the SSL object, so
	 * hand it a copy of the cached response. */
	if (SSL_set_tlsext_status_ocsp_resp (ssl, copy, (int) len) != 1) {
		OPENSSL_free (copy);
		return SSL_TLSEXT_ERR_NOACK;
	}

	return SSL_TLSEXT_ERR_OK;
}

#endif /* OCSP_ENABLED */
