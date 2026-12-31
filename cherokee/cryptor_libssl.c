/* -*- Mode: C; tab-width: 8; indent-tabs-mode: t; c-basic-offset: 8 -*- */

/* Cherokee
 *
 * Authors:
 *      Alvaro Lopez Ortega <alvaro@alobbs.com>
 *
 * Copyright (C) 2001-2026 Alvaro Lopez Ortega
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

/* IN CASE THIS PLUG-IN IS COMPILED WITH OPENSSL:
 *
 * In addition, as a special exception, the copyright holders give
 * permission to link the code of portions of this program with the
 * OpenSSL library under certain conditions as described in each
 * individual source file, and distribute linked combinations
 * including the two.
 *
 * You must obey the GNU General Public License in all respects for
 * all of the code used other than OpenSSL.  If you modify file(s)
 * with this exception, you may extend this exception to your version
 * of the file(s), but you are not obligated to do so.  If you do not
 * wish to do so, delete this exception statement from your version.
 * If you delete this exception statement from all source files in the
 * program, then also delete it here.
 */

#include "common-internal.h"
#include "cryptor_libssl.h"
#include "virtual_server.h"
#include "socket.h"
#include "util.h"
#include "server-protected.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <sys/stat.h>
#include <unistd.h>

#define ENTRIES "crypto,ssl"

/* OpenSSL 1.1.0 and later perform automatic initialization and use
 * internal locking. LibreSSL still follows the OpenSSL 1.0 API model. */
#if defined(LIBRESSL_VERSION_NUMBER)
# define CRYPTOR_OPENSSL_MODERN 0
#elif OPENSSL_VERSION_NUMBER >= 0x10100000L
# define CRYPTOR_OPENSSL_MODERN 1
#else
# define CRYPTOR_OPENSSL_MODERN 0
#endif

/* TLS 1.3 support and its separate cipher-suite configuration exist
 * since OpenSSL 1.1.1 and in LibreSSL builds with TLS 1.3. */
#if (!defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER >= 0x10101000L) || \
    (defined(LIBRESSL_VERSION_NUMBER) && defined(LIBRESSL_HAS_TLS1_3))
# define CRYPTOR_HAS_TLS13 1
#else
# define CRYPTOR_HAS_TLS13 0
#endif

/* Automatic DH group selection is an OpenSSL 1.1 feature. */
#if CRYPTOR_OPENSSL_MODERN && defined(SSL_CTRL_SET_DH_AUTO)
# define CRYPTOR_DH_AUTO 1
#else
# define CRYPTOR_DH_AUTO 0
#endif

/* Diffie-Hellman can be compiled out of OpenSSL (OPENSSL_NO_DH). */
#if defined(OPENSSL_NO_DH)
# define CRYPTOR_HAS_DH 0
#else
# define CRYPTOR_HAS_DH 1
#endif

/* OpenSSL 3.0 and newer configure DH parameters through EVP_PKEY
 * (SSL_CTX_set0_tmp_dh_pkey). The low-level DH API and the embedded
 * parameter sets are kept for OpenSSL 1.0.x/1.1.x and LibreSSL. */
#if !defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER >= 0x30000000L
# define CRYPTOR_OPENSSL_3 1
#else
# define CRYPTOR_OPENSSL_3 0
#endif

/* Provider loading (OSSL_PROVIDER) exists since OpenSSL 3.0.  LibreSSL
 * has no provider API, so it is excluded explicitly. */
#if CRYPTOR_OPENSSL_3
# define CRYPTOR_HAS_PROVIDER 1
#else
# define CRYPTOR_HAS_PROVIDER 0
#endif

#if CRYPTOR_HAS_DH
# if CRYPTOR_OPENSSL_3
#  define CRYPTOR_DH_PARAM_TYPE EVP_PKEY
#  define cryptor_dh_param_free EVP_PKEY_free
# else
#  define CRYPTOR_DH_PARAM_TYPE DH
#  define cryptor_dh_param_free DH_free
# endif
#endif

/* Client session caching helpers (SSL_SESSION_dup, is_resumable) exist
 * since OpenSSL 1.1.1 and in LibreSSL 4.3 and newer (SSL_SESSION_dup
 * was added in 4.3; older builds keep the library's internal client
 * cache). LibreSSL's SSL_SESSION_is_resumable() always returns 0, so
 * it is not consulted on LibreSSL. */
#if (!defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER >= 0x10101000L) || \
    (defined(LIBRESSL_VERSION_NUMBER) && LIBRESSL_VERSION_NUMBER >= 0x4030000fL)
# define CRYPTOR_CLIENT_SESSION_CACHE 1
#else
# define CRYPTOR_CLIENT_SESSION_CACHE 0
#endif

/* ALPN (RFC 7301) exists since OpenSSL 1.0.2 and in LibreSSL. */
#if !defined(OPENSSL_NO_TLSEXT) && \
    (OPENSSL_VERSION_NUMBER >= 0x10002000L) && \
    defined(TLSEXT_TYPE_application_layer_protocol_negotiation)
# define CRYPTOR_HAS_ALPN 1
#else
# define CRYPTOR_HAS_ALPN 0
#endif

/* The OCSP stapling status-request callback exists since OpenSSL 0.9.8. */
#if !defined(OPENSSL_NO_TLSEXT) && defined(SSL_CTRL_SET_TLSEXT_STATUS_REQ_CB)
# define CRYPTOR_HAS_OCSP 1
#else
# define CRYPTOR_HAS_OCSP 0
#endif

/* Static ticket keys are used by OpenSSL for TLS 1.2 and TLS 1.3
 * stateless session tickets.  The expected length is queried from the
 * library (48 bytes up to OpenSSL 3.1 and in LibreSSL, 80 from 3.2). */
#if !defined(OPENSSL_NO_TLSEXT) && \
    defined(SSL_CTRL_SET_TLSEXT_TICKET_KEYS) && \
    defined(SSL_CTRL_GET_TLSEXT_TICKET_KEYS)
# define CRYPTOR_HAS_TICKET_KEYS 1
#else
# define CRYPTOR_HAS_TICKET_KEYS 0
#endif

/* Key-exchange group preferences exist since OpenSSL 1.0.2 and in
 * LibreSSL; the API was renamed from curves to groups in 1.1.1. */
#if defined(SSL_CTRL_SET_GROUPS_LIST)
# define CRYPTOR_HAS_GROUPS 1
# define cryptor_ctx_set_groups_list(ctx, list) SSL_CTX_set1_groups_list(ctx, list)
#elif defined(SSL_CTRL_SET_CURVES_LIST)
# define CRYPTOR_HAS_GROUPS 1
# define cryptor_ctx_set_groups_list(ctx, list) SSL_CTX_set1_curves_list(ctx, list)
#else
# define CRYPTOR_HAS_GROUPS 0
#endif

/* Security levels exist since OpenSSL 1.1.0 and in LibreSSL 3.8. */
#if (!defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER >= 0x10100000L) || \
    (defined(LIBRESSL_VERSION_NUMBER) && LIBRESSL_VERSION_NUMBER >= 0x3080000fL)
# define CRYPTOR_HAS_SECURITY_LEVEL 1
#else
# define CRYPTOR_HAS_SECURITY_LEVEL 0
#endif

/* Negotiated key-exchange group name.  SSL_get0_group_name() exists
 * since OpenSSL 3.2 and returns the spelling accepted by the group list
 * for every group, including those without an OpenSSL NID such as the
 * hybrid post-quantum groups.  OpenSSL 3.0/3.1 only have
 * SSL_get_negotiated_group(), whose NID resolves classic groups only.
 * Both calls are guarded by the OpenSSL version and the declarations
 * the headers carry, so a 1.x or LibreSSL build never references a
 * missing symbol; LibreSSL support is not assumed. */
#if !defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER >= 0x30200000L
# define CRYPTOR_HAS_GROUP_NAME 1
#else
# define CRYPTOR_HAS_GROUP_NAME 0
#endif

#if !CRYPTOR_HAS_GROUP_NAME && \
    !defined(LIBRESSL_VERSION_NUMBER) && OPENSSL_VERSION_NUMBER >= 0x30000000L && \
    defined(SSL_CTRL_GET_NEGOTIATED_GROUP)
# define CRYPTOR_HAS_NEGOTIATED_GROUP 1
#else
# define CRYPTOR_HAS_NEGOTIATED_GROUP 0
#endif

/* Maximum passphrase length accepted from a password file.  TLS
 * libraries pass a 1024-byte buffer to the PEM password callback, which
 * must also hold the terminating NUL; 512 leaves ample margin. */
#define CRYPTOR_KEY_PASSWORD_MAX 512

/* Provider list limits: at most CRYPTOR_PROVIDERS_MAX names, each no
 * longer than CRYPTOR_PROVIDER_NAME_MAX bytes.  OpenSSL provider names
 * are short identifiers ("default", "legacy", "oqsprovider", ...). */
#define CRYPTOR_PROVIDERS_MAX      16
#define CRYPTOR_PROVIDER_NAME_MAX  64

#if CRYPTOR_HAS_PROVIDER
#include <openssl/provider.h>
#endif

#if !CRYPTOR_OPENSSL_MODERN
static pthread_mutex_t *locks;
static size_t           locks_num;
#endif

#if CRYPTOR_HAS_DH
# if CRYPTOR_OPENSSL_3
static EVP_PKEY *dh_param_2048 = NULL;
static EVP_PKEY *dh_param_4096 = NULL;
# else
static DH *dh_param_2048 = NULL;
static DH *dh_param_4096 = NULL;
# endif
#endif

#include "cryptor_libssl_compat.h"

#if CRYPTOR_HAS_DH && !CRYPTOR_OPENSSL_3
#include "cryptor_libssl_dh_2048.c"
#include "cryptor_libssl_dh_4096.c"
#endif

#define CLEAR_LIBSSL_ERRORS                                             \
	do {                                                            \
		unsigned long openssl_error;                            \
		char          openssl_error_buf[256];                   \
		while ((openssl_error = ERR_get_error()) != 0) {        \
			ERR_error_string_n (openssl_error,              \
			                    openssl_error_buf,          \
			                    sizeof(openssl_error_buf)); \
			TRACE(ENTRIES, "Ignoring libssl error: %s\n",   \
			      openssl_error_buf);                     \
		}                                                       \
	} while(0)


static ret_t
_free (cherokee_cryptor_libssl_t *cryp)
{
#if CRYPTOR_HAS_DH
	/* DH Parameters
	 */
	if (dh_param_2048 != NULL) {
		cryptor_dh_param_free (dh_param_2048);
		dh_param_2048 = NULL;
	}

	if (dh_param_4096 != NULL) {
		cryptor_dh_param_free (dh_param_4096);
		dh_param_4096 = NULL;
	}
#endif

	OPENSSL_cleanse (cryp->ticket_keys, sizeof (cryp->ticket_keys));
	cherokee_buffer_mrproper (&cryp->groups);
	cherokee_buffer_mrproper (&cryp->providers);
	cherokee_buffer_mrproper (&cryp->ticket_key_file);

#if CRYPTOR_HAS_PROVIDER
	{
		cuint_t n;

		/* Unload the providers this cryptor loaded.  The default
		 * provider keeps working without a handle, so an operator
		 * listing "default" does not lose it when the module is
		 * freed. */
		for (n = 0; n < CRYPTOR_PROVIDERS_MAX; n++) {
			if (cryp->provider_handles[n] != NULL) {
				OSSL_PROVIDER_unload ((OSSL_PROVIDER *)cryp->provider_handles[n]);
				cryp->provider_handles[n] = NULL;
			}
		}
	}
#endif

#if !CRYPTOR_OPENSSL_MODERN
	/* Release the legacy OpenSSL threading callback state.
	 */
	if (locks != NULL) {
		cuint_t n;

		for (n = 0; n < locks_num; n++) {
			CHEROKEE_MUTEX_DESTROY (&locks[n]);
		}

		free (locks);
		locks     = NULL;
		locks_num = 0;
	}

	/* Free loaded error strings and algorithms. These calls are
	 * deprecated no-ops on OpenSSL 1.1.0 and newer.
	 */
	ERR_free_strings();
	EVP_cleanup();
#endif

	cherokee_cryptor_free_base (CRYPTOR(cryp));
	return ret_ok;
}

static ret_t
apply_groups (SSL_CTX *context, cherokee_cryptor_libssl_t *cryp)
{
	char error[256];

	if (cherokee_buffer_is_empty (&cryp->groups))
		return ret_ok;

#if CRYPTOR_HAS_GROUPS
	if (cryptor_ctx_set_groups_list (context, cryp->groups.buf) != 1) {
		OPENSSL_LAST_ERROR (error, sizeof (error));
		LOG_ERROR (CHEROKEE_ERROR_SSL_GROUPS, cryp->groups.buf, error);
		return ret_error;
	}
	return ret_ok;
#else
	LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_GROUPS_UNSUPPORTED);
	return ret_error;
#endif
}


static ret_t
apply_security_level (SSL_CTX *context, cherokee_cryptor_libssl_t *cryp)
{
	if (cryp->security_level < 0)
		return ret_ok;

#if CRYPTOR_HAS_SECURITY_LEVEL
	SSL_CTX_set_security_level (context, (int) cryp->security_level);
	return ret_ok;
#else
	LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_SECURITY_LEVEL_UNSUPPORTED);
	return ret_error;
#endif
}


#if CRYPTOR_HAS_PROVIDER
static ret_t
validate_providers (const char *providers)
{
	const char *p;
	cuint_t     count;

	p     = providers;
	count = 0;

	while (true) {
		const char *end;
		cuint_t     len;
		cuint_t     i;

		end = strchr (p, ':');
		if (end == NULL) {
			end = p + strlen (p);
		}

		len = (cuint_t) (end - p);
		if (len == 0) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_PROVIDER, providers,
			              "empty provider name");
			return ret_error;
		}
		if (len > CRYPTOR_PROVIDER_NAME_MAX) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_PROVIDER, providers,
			              "provider name too long");
			return ret_error;
		}

		/* Provider names are plain module identifiers.  Reject
		 * whitespace, control characters and anything that could be
		 * mistaken for a path (the module path comes from the system
		 * OpenSSL configuration). */
		for (i = 0; i < len; i++) {
			unsigned char c = (unsigned char) p[i];

			if ((c < 0x21) || (c > 0x7e)) {
				LOG_CRITICAL (CHEROKEE_ERROR_SSL_PROVIDER, providers,
				              "invalid character in provider name");
				return ret_error;
			}
		}

		count++;
		if (count > CRYPTOR_PROVIDERS_MAX) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_PROVIDER, providers,
			              "too many providers");
			return ret_error;
		}

		if (*end == '\0')
			break;
		p = end + 1;
	}

	return ret_ok;
}


static cherokee_boolean_t
provider_name_loaded (cherokee_cryptor_libssl_t *cryp, const char *name, cuint_t count)
{
	cuint_t i;

	for (i = 0; i < count; i++) {
		OSSL_PROVIDER *handle = (OSSL_PROVIDER *) cryp->provider_handles[i];
		const char    *loaded = OSSL_PROVIDER_get0_name (handle);

		if ((loaded != NULL) && (strcmp (loaded, name) == 0))
			return true;
	}
	return false;
}


static ret_t
load_providers (cherokee_cryptor_libssl_t *cryp)
{
	const char *p;
	cuint_t     count;

	if (cherokee_buffer_is_empty (&cryp->providers))
		return ret_ok;

	p     = cryp->providers.buf;
	count = 0;

	while (true) {
		const char    *end;
		char           name[CRYPTOR_PROVIDER_NAME_MAX + 1];
		cuint_t        len;
		OSSL_PROVIDER *handle;
		char           error[256];

		end = strchr (p, ':');
		if (end == NULL) {
			end = p + strlen (p);
		}

		len = (cuint_t) (end - p);
		memcpy (name, p, len);
		name[len] = '\0';

		/* A repeated name is not loaded twice: the second reference
		 * would be a second handle to unload later. */
		if (! provider_name_loaded (cryp, name, count)) {
			handle = OSSL_PROVIDER_load (NULL, name);
			if (handle == NULL) {
				OPENSSL_LAST_ERROR (error, sizeof (error));
				LOG_CRITICAL (CHEROKEE_ERROR_SSL_PROVIDER, name, error);
				return ret_error;
			}
			cryp->provider_handles[count++] = handle;
			cryp->provider_handles[count]   = NULL;
		}

		if (*end == '\0')
			break;
		p = end + 1;
	}

	return ret_ok;
}
#else
static ret_t
load_providers (cherokee_cryptor_libssl_t *cryp)
{
	if (! cherokee_buffer_is_empty (&cryp->providers)) {
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_PROVIDER_UNSUPPORTED);
		return ret_error;
	}
	return ret_ok;
}
#endif /* CRYPTOR_HAS_PROVIDER */


#if CRYPTOR_HAS_GROUPS
static ret_t
validate_groups (const char *groups)
{
	SSL_CTX *probe;
	char     error[256];

	probe = SSL_CTX_new (SSLv23_server_method());
	if (probe == NULL) {
		OPENSSL_LAST_ERROR (error, sizeof (error));
		LOG_ERROR (CHEROKEE_ERROR_SSL_CREATE_CTX, error);
		return ret_error;
	}

	if (cryptor_ctx_set_groups_list (probe, groups) != 1) {
		OPENSSL_LAST_ERROR (error, sizeof (error));
		LOG_CRITICAL (CHEROKEE_ERROR_SSL_GROUPS, groups, error);
		SSL_CTX_free (probe);
		return ret_error;
	}

	SSL_CTX_free (probe);
	CLEAR_LIBSSL_ERRORS;
	return ret_ok;
}
#endif


#if !CRYPTOR_HAS_DH
static ret_t
check_dh_params_supported (cherokee_config_node_t *conf)
{
	cherokee_buffer_t *buf;
	static const char *keys[] = { "dh_param2048", "dh_param4096" };
	size_t             i;

	for (i = 0; i < sizeof (keys) / sizeof (keys[0]); i++) {
		if ((cherokee_config_node_read (conf, keys[i], &buf) == ret_ok) &&
		    (! cherokee_buffer_is_empty (buf)))
		{
			LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_DH_UNSUPPORTED);
			return ret_error;
		}
	}

	return ret_ok;
}
#else

static ret_t
try_read_dh_param (cherokee_config_node_t  *conf,
                   CRYPTOR_DH_PARAM_TYPE **dh,
                   int                      bitsize)
{
	ret_t              ret;
	cherokee_buffer_t *buf;
	cherokee_buffer_t  confentry = CHEROKEE_BUF_INIT;
#if CRYPTOR_OPENSSL_3
	BIO               *bio = NULL;
#else
	FILE              *paramfile = NULL;
#endif

	cherokee_buffer_add_va (&confentry, "dh_param%d", bitsize);

	/* Read the configuration parameter
	 */
	ret = cherokee_config_node_read (conf, confentry.buf, &buf);
	if ((ret != ret_ok) || cherokee_buffer_is_empty (buf)) {
		ret = ret_ok;
		goto out;
	}

#if CRYPTOR_OPENSSL_3
	/* Read the file into an EVP_PKEY for SSL_CTX_set0_tmp_dh_pkey() */
	bio = BIO_new_file (buf->buf, "r");
	if (bio == NULL) {
		TRACE(ENTRIES, "Cannot open file %s\n", buf->buf);
		ret = ret_file_not_found;
		goto out;
	}

	*dh = PEM_read_bio_Parameters (bio, NULL);
	if ((*dh == NULL) || (EVP_PKEY_is_a (*dh, "DH") != 1)) {
		EVP_PKEY_free (*dh);
		*dh = NULL;
		TRACE(ENTRIES, "Failed to load DH PEM %s\n", buf->buf);
		ret = ret_error;
		goto out;
	}
#else
	/* Read the file
	 */
	paramfile = fopen (buf->buf, "r");
	if (paramfile == NULL) {
		TRACE(ENTRIES, "Cannot open file %s\n", buf->buf);
		ret = ret_file_not_found;
		goto out;
	}

	/* Process the content
	 */
	*dh = PEM_read_DHparams (paramfile, NULL, NULL, NULL);
	if (*dh == NULL) {
		TRACE(ENTRIES, "Failed to load PEM %s\n", buf->buf);
		ret = ret_error;
		goto out;
	}
#endif

	ret = ret_ok;

out:
	/* Clean up
	 */
#if CRYPTOR_OPENSSL_3
	if (bio != NULL)
		BIO_free (bio);
#else
	if (paramfile != NULL)
		fclose (paramfile);
#endif

	cherokee_buffer_mrproper (&confentry);
	return ret;
}

#if !CRYPTOR_OPENSSL_3
static ret_t
ensure_dh_param (int bitsize)
{
	DH **slot = (bitsize == 2048) ? &dh_param_2048 : &dh_param_4096;

	if (*slot == NULL) {
		*slot = (bitsize == 2048) ? get_dh2048() : get_dh4096();
		if (*slot == NULL)
			return ret_error;
	}

	return ret_ok;
}


#if !CRYPTOR_DH_AUTO
static ret_t
ensure_dh_params (void)
{
	if (ensure_dh_param (2048) != ret_ok)
		return ret_error;
	if (ensure_dh_param (4096) != ret_ok)
		return ret_error;

	return ret_ok;
}
#endif
#endif /* !CRYPTOR_OPENSSL_3 */
#endif /* CRYPTOR_HAS_DH */

#if CRYPTOR_HAS_DH && CRYPTOR_OPENSSL_3
static EVP_PKEY *
get_ffdhe_param (int bitsize)
{
	EVP_PKEY_CTX *pctx;
	EVP_PKEY     *pkey = NULL;
	const char   *group;

	group = (bitsize == 2048) ? "ffdhe2048" : "ffdhe4096";

	pctx = EVP_PKEY_CTX_new_from_name (NULL, "DH", NULL);
	if (pctx == NULL)
		return NULL;

	if ((EVP_PKEY_paramgen_init (pctx) <= 0) ||
	    (EVP_PKEY_CTX_set_group_name (pctx, group) <= 0) ||
	    (EVP_PKEY_paramgen (pctx, &pkey) <= 0))
	{
		EVP_PKEY_free (pkey);
		EVP_PKEY_CTX_free (pctx);
		return NULL;
	}

	EVP_PKEY_CTX_free (pctx);
	return pkey;
}
#endif


#if CRYPTOR_HAS_TICKET_KEYS
/* Read a static ticket key file.  `key_len` is the length the TLS
 * library expects.  Returns ret_file_not_found when the file does not
 * exist so callers can tell it apart from an unreadable or malformed
 * file.
 */
static ret_t
read_ticket_key_file (const char *path, unsigned char *keys, cuint_t key_len,
                      char *err, size_t err_size)
{
	struct stat st;
	int         fd;
	ssize_t     n;
	cuint_t     done;

	/* O_NONBLOCK so a FIFO cannot block the startup before the
	 * regular-file check below rejects it. */
	fd = open (path, O_RDONLY | O_NONBLOCK);
	if (fd < 0) {
		if (errno == ENOENT) {
			snprintf (err, err_size, "the file does not exist");
			return ret_file_not_found;
		}
		snprintf (err, err_size, "%s", strerror (errno));
		return ret_error;
	}

	if (fstat (fd, &st) != 0) {
		snprintf (err, err_size, "%s", strerror (errno));
		close (fd);
		return ret_error;
	}

	if (! S_ISREG (st.st_mode)) {
		close (fd);
		snprintf (err, err_size, "not a regular file");
		return ret_error;
	}

	if ((st.st_size < 0) || ((cullong_t) st.st_size != (cullong_t) key_len)) {
		snprintf (err, err_size, "expected %d bytes, found %ld",
		          (int) key_len, (long) st.st_size);
		close (fd);
		return ret_error;
	}

	done = 0;
	while (done < key_len) {
		n = read (fd, keys + done, (size_t) (key_len - done));
		if (n < 0) {
			if (errno == EINTR)
				continue;
			snprintf (err, err_size, "%s", strerror (errno));
			close (fd);
			return ret_error;
		}
		if (n == 0)
			break;
		done += (cuint_t) n;
	}
	close (fd);

	if (done != key_len) {
		snprintf (err, err_size, "short read: %d of %d bytes",
		          (int) done, (int) key_len);
		return ret_error;
	}

	if ((st.st_mode & 0077) != 0)
		LOG_WARNING (CHEROKEE_ERROR_SSL_TICKET_KEY_PERMS, path);

	return ret_ok;
}

/* Create the configured ticket key file when it is missing.  The key is
 * written to a temporary file in the same directory and linked into
 * place, so readers never see a partial key and an existing file (for
 * example one created by a racing worker) is never replaced.
 */
static ret_t
create_ticket_key_file (const char *path, unsigned char *keys, cuint_t key_len,
                        char *err, size_t err_size)
{
	cherokee_buffer_t tmp = CHEROKEE_BUF_INIT;
	int               fd;
	ssize_t           n;
	cuint_t           done;
	ret_t             ret = ret_error;

	if (RAND_bytes (keys, (int) key_len) != 1) {
		snprintf (err, err_size, "cannot generate random key bytes");
		return ret_error;
	}

	if (cherokee_buffer_add_va (&tmp, "%s.tmp.%ld", path, (long) getpid ()) != ret_ok) {
		cherokee_buffer_mrproper (&tmp);
		snprintf (err, err_size, "out of memory");
		return ret_error;
	}

	fd = open (tmp.buf, O_WRONLY | O_CREAT | O_EXCL, 0600);
	if (fd < 0) {
		snprintf (err, err_size, "cannot create '%s': %s", tmp.buf, strerror (errno));
		goto out;
	}

	/* The mode passed to open() is masked by the umask; the key file
	 * must stay private to its owner. */
	if (fchmod (fd, 0600) != 0) {
		snprintf (err, err_size, "cannot set the mode of '%s': %s",
		          tmp.buf, strerror (errno));
		close (fd);
		unlink (tmp.buf);
		goto out;
	}

	done = 0;
	while (done < key_len) {
		n = write (fd, keys + done, (size_t) (key_len - done));
		if (n <= 0) {
			if ((n < 0) && (errno == EINTR))
				continue;
			snprintf (err, err_size, "cannot write '%s': %s",
			          tmp.buf, (n < 0) ? strerror (errno) : "short write");
			close (fd);
			unlink (tmp.buf);
			goto out;
		}
		done += (cuint_t) n;
	}

	if (close (fd) != 0) {
		snprintf (err, err_size, "cannot write '%s': %s", tmp.buf, strerror (errno));
		unlink (tmp.buf);
		goto out;
	}

	if (link (tmp.buf, path) == 0) {
		unlink (tmp.buf);
		ret = ret_ok;
		goto out;
	}

	if (errno == EEXIST) {
		/* Another worker created the file first; use its key. */
		unlink (tmp.buf);
		ret = read_ticket_key_file (path, keys, key_len, err, err_size);
		goto out;
	}

	snprintf (err, err_size, "cannot link '%s' to '%s': %s",
	          tmp.buf, path, strerror (errno));
	unlink (tmp.buf);

out:
	cherokee_buffer_mrproper (&tmp);
	return ret;
}

/* Load (or create) the configured ticket key once per worker, on the
 * first TLS virtual server.  With no file configured the library keeps
 * its own random per-context keys.
 */
static ret_t
ensure_ticket_keys (cherokee_cryptor_libssl_t *cryp, cuint_t key_len)
{
	char  err[256];
	ret_t ret;

	if (cryp->ticket_keys_loaded) {
		if (cryp->ticket_keys_len != key_len) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_TICKET_KEY_CONFIG,
			              "inconsistent ticket key length between TLS contexts");
			return ret_error;
		}
		return ret_ok;
	}

	ret = read_ticket_key_file (cryp->ticket_key_file.buf, cryp->ticket_keys,
	                            key_len, err, sizeof (err));
	if ((ret == ret_file_not_found) && cryp->ticket_key_generate) {
		TRACE (ENTRIES, "Creating ticket key file '%s'\n", cryp->ticket_key_file.buf);
		ret = create_ticket_key_file (cryp->ticket_key_file.buf, cryp->ticket_keys,
		                              key_len, err, sizeof (err));
		if (ret != ret_ok) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_TICKET_KEY_CREATE,
			              cryp->ticket_key_file.buf, err);
			return ret_error;
		}
		cryp->ticket_keys_len    = key_len;
		cryp->ticket_keys_loaded = true;
		return ret_ok;
	}

	if (ret != ret_ok) {
		LOG_CRITICAL (CHEROKEE_ERROR_SSL_TICKET_KEY_READ,
		              cryp->ticket_key_file.buf, err);
		return ret_error;
	}

	TRACE (ENTRIES, "Loaded ticket key file '%s'\n", cryp->ticket_key_file.buf);
	cryp->ticket_keys_len    = key_len;
	cryp->ticket_keys_loaded = true;
	return ret_ok;
}
#endif /* CRYPTOR_HAS_TICKET_KEYS */


static ret_t
_configure (cherokee_cryptor_t     *cryp,
            cherokee_config_node_t *conf,
            cherokee_server_t      *srv)
{
	cherokee_cryptor_libssl_t *cryp_ssl = CRYPTOR_SSL(cryp);
	cherokee_buffer_t         *buf;
	cherokee_boolean_t         bval;
	int                        ival;
	ret_t                      ret;

	UNUSED(srv);

	/* OpenSSL providers.  Parsed and loaded first: a provider changes
	 * which groups and algorithms the validation probe context below
	 * can see, so it must be in place before validate_groups() runs and
	 * before any context is created.  _configure() runs during
	 * configuration load, before daemonize, chroot and setuid, so the
	 * module must be reachable through the system OpenSSL module path
	 * at startup; the loaded DSO stays mapped after a chroot. */
	if (cherokee_config_node_read (conf, "providers", &buf) == ret_ok) {
		cherokee_buffer_clean (&cryp_ssl->providers);
		if (! cherokee_buffer_is_empty (buf)) {
			ret = cherokee_buffer_add_buffer (&cryp_ssl->providers, buf);
			if (ret != ret_ok)
				return ret;
		}
	}

	if (! cherokee_buffer_is_empty (&cryp_ssl->providers)) {
#if CRYPTOR_HAS_PROVIDER
		ret = validate_providers (cryp_ssl->providers.buf);
		if (ret != ret_ok)
			return ret;

		ret = load_providers (cryp_ssl);
		if (ret != ret_ok)
			return ret;
#else
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_PROVIDER_UNSUPPORTED);
		return ret_error;
#endif
	}

	/* Server-wide key-exchange groups and OpenSSL security level.
	 * Both apply to every server and upstream client context. */
	if (cherokee_config_node_read (conf, "groups", &buf) == ret_ok) {
		cherokee_buffer_clean (&cryp_ssl->groups);
		if (! cherokee_buffer_is_empty (buf)) {
			ret = cherokee_buffer_add_buffer (&cryp_ssl->groups, buf);
			if (ret != ret_ok)
				return ret;
		}
	}

	if (! cherokee_buffer_is_empty (&cryp_ssl->groups)) {
#if CRYPTOR_HAS_GROUPS
		ret = validate_groups (cryp_ssl->groups.buf);
		if (ret != ret_ok)
			return ret;
#else
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_GROUPS_UNSUPPORTED);
		return ret_error;
#endif
	}

	if (cherokee_config_node_read (conf, "security_level", &buf) == ret_ok) {
		if (! cherokee_buffer_is_empty (buf)) {
			if ((buf->buf == NULL) || (buf->len != 1) ||
			    (buf->buf[0] < '0') || (buf->buf[0] > '5')) {
				LOG_CRITICAL (CHEROKEE_ERROR_SSL_SECURITY_LEVEL, buf->buf);
				return ret_error;
			}
			cryp_ssl->security_level = (cint_t) (buf->buf[0] - '0');
		}
	}

#if !CRYPTOR_HAS_SECURITY_LEVEL
	if (cryp_ssl->security_level >= 0) {
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_SECURITY_LEVEL_UNSUPPORTED);
		return ret_error;
	}
#endif

#if CRYPTOR_HAS_DH
	ret = try_read_dh_param (conf, &dh_param_2048, 2048);
	if (ret != ret_ok)
		return ret;

	ret = try_read_dh_param (conf, &dh_param_4096, 4096);
	if (ret != ret_ok)
		return ret;
#else
	ret = check_dh_params_supported (conf);
	if (ret != ret_ok)
		return ret;
#endif

	/* Shared session ticket keys and session timeout.  Only the
	 * settings are read here; the key file is loaded (or created) on
	 * the first TLS virtual server, after daemonizing and before
	 * chroot/setuid, so testing the configuration has no side effects.
	 */
	if (cherokee_config_node_read (conf, "ticket_key_file", &buf) == ret_ok) {
		cherokee_buffer_clean (&cryp_ssl->ticket_key_file);
		if (! cherokee_buffer_is_empty (buf))
			cherokee_buffer_add_buffer (&cryp_ssl->ticket_key_file, buf);
	}

	ret = cherokee_config_node_read_bool (conf, "ticket_key_generate", &bval);
	if (ret == ret_ok) {
		cryp_ssl->ticket_key_generate = bval;
	} else if (ret == ret_error) {
		LOG_CRITICAL (CHEROKEE_ERROR_SSL_TICKET_KEY_CONFIG,
		              "ticket_key_generate must be 0 or 1");
		return ret_error;
	}

	if (cryp_ssl->ticket_key_generate && cherokee_buffer_is_empty (&cryp_ssl->ticket_key_file)) {
		LOG_CRITICAL (CHEROKEE_ERROR_SSL_TICKET_KEY_CONFIG,
		              "ticket_key_generate requires ticket_key_file");
		return ret_error;
	}

#if !CRYPTOR_HAS_TICKET_KEYS
	if ((! cherokee_buffer_is_empty (&cryp_ssl->ticket_key_file)) ||
	    cryp_ssl->ticket_key_generate)
	{
		LOG_CRITICAL (CHEROKEE_ERROR_SSL_TICKET_KEY_CONFIG,
		              "this TLS library does not support static ticket keys");
		return ret_error;
	}
#endif

	if (cherokee_config_node_read (conf, "session_timeout", &buf) == ret_ok) {
		ret = cherokee_atoi (buf->buf, &ival);
		if ((ret != ret_ok) || (ival <= 0)) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_SESSION_TIMEOUT, buf->buf);
			return ret_error;
		}
		cryp_ssl->session_timeout = (cuint_t) ival;
	}

	/* The legacy temporary-DH callback only reads these pointers during
	 * handshakes, so prepare them once before worker threads start. On
	 * modern OpenSSL the automatic selection is used unless an explicit
	 * length is configured, so defer embedded parameter creation. */
#if CRYPTOR_HAS_DH && !CRYPTOR_OPENSSL_3 && !CRYPTOR_DH_AUTO
	return ensure_dh_params ();
#else
	return ret_ok;
#endif
}

static ret_t
_vserver_free (cherokee_cryptor_vserver_libssl_t *cryp_vsrv)
{
	if (cryp_vsrv->context != NULL) {
		SSL_CTX_free (cryp_vsrv->context);
		cryp_vsrv->context = NULL;
	}

	if (cryp_vsrv->ocsp != NULL) {
		cherokee_ocsp_free (cryp_vsrv->ocsp);
		cryp_vsrv->ocsp = NULL;
	}

	free (cryp_vsrv);
	return ret_ok;
}

/* Options that may differ between virtual server contexts and must be
 * re-applied exactly when SNI switches the SSL_CTX of a handshake. */
static long
_cryptor_options_mask (void)
{
	long mask = SSL_OP_NO_SSLv2 | SSL_OP_NO_SSLv3 | SSL_OP_NO_TLSv1;

#ifdef SSL_OP_NO_TLSv1_1
	mask |= SSL_OP_NO_TLSv1_1;
#endif
#ifdef SSL_OP_NO_TLSv1_2
	mask |= SSL_OP_NO_TLSv1_2;
#endif
#ifdef SSL_OP_NO_TLSv1_3
	mask |= SSL_OP_NO_TLSv1_3;
#endif
#ifdef SSL_OP_CIPHER_SERVER_PREFERENCE
	mask |= SSL_OP_CIPHER_SERVER_PREFERENCE;
#endif
#ifdef SSL_OP_NO_COMPRESSION
	mask |= SSL_OP_NO_COMPRESSION;
#endif
#ifdef SSL_OP_NO_RENEGOTIATION
	mask |= SSL_OP_NO_RENEGOTIATION;
#endif

	return mask;
}


/* LibreSSL counts the leaf certificate in the verification chain depth,
 * while OpenSSL counts intermediate links. Adjust the configured depth
 * so ssl_verify_depth has the same meaning on both libraries. */
static int
_verify_depth (cherokee_virtual_server_t *vsrv)
{
#if defined(LIBRESSL_VERSION_NUMBER)
	if (vsrv->verify_depth < (cuint_t) INT_MAX)
		return (int) vsrv->verify_depth + 1;
	return INT_MAX;
#else
	return (int) vsrv->verify_depth;
#endif
}


/* Protocol and option policy shared by the server and client contexts:
 * SSLv2/SSLv3 are always disabled and versions follow the server-wide
 * server!tls!protocol!* settings.
 */
static long
_protocol_options (cherokee_cryptor_t *cryp)
{
	long options = SSL_OP_NO_SSLv2 | SSL_OP_NO_SSLv3;

	if (! cryp->allow_TLSv1) {
		options |= SSL_OP_NO_TLSv1;
	}

#ifdef SSL_OP_NO_TLSv1_1
	if (! cryp->allow_TLSv1_1) {
		options |= SSL_OP_NO_TLSv1_1;
	}
#endif

#ifdef SSL_OP_NO_TLSv1_2
	if (! cryp->allow_TLSv1_2) {
		options |= SSL_OP_NO_TLSv1_2;
	}
#endif

#ifdef SSL_OP_NO_TLSv1_3
	if (! cryp->allow_TLSv1_3) {
		options |= SSL_OP_NO_TLSv1_3;
	}
#endif

#ifdef SSL_OP_NO_RENEGOTIATION
	options |= SSL_OP_NO_RENEGOTIATION;
#endif

#ifdef SSL_OP_NO_COMPRESSION
	options |= SSL_OP_NO_COMPRESSION;
#endif

	return options;
}


ret_t
cherokee_cryptor_libssl_find_vserver (SSL *ssl,
                                      cherokee_server_t     *srv,
                                      cherokee_buffer_t     *servername,
                                      cherokee_connection_t *conn)
{
	ret_t                      ret;
	cherokee_virtual_server_t *vsrv = NULL;
	SSL_CTX                   *ctx;
	SSL_CTX                   *new_ctx;
	char                       errbuf[256];

	/* Try to match the connection to a server
	 */

	ret = cherokee_server_get_vserver(srv, servername, conn, &vsrv);
	if ((ret != ret_ok) || (vsrv == NULL)) {
		LOG_ERROR (CHEROKEE_ERROR_SSL_SRV_MATCH, servername->buf);
		return ret_error;
	}

	TRACE (ENTRIES, "Setting new TLS context. Virtual host='%s'\n",
	       vsrv->name.buf);

	/* Check whether the Virtual Server supports TLS
	 */
	if ((vsrv->cryptor == NULL) ||
	    (CRYPTOR_VSRV_SSL(vsrv->cryptor)->context == NULL))
	{
		TRACE (ENTRIES, "Virtual server '%s' does not support SSL\n", servername->buf);
		return ret_error;
	}

	/* Set the new SSL context
	 */
	new_ctx = CRYPTOR_VSRV_SSL(vsrv->cryptor)->context;
	ctx = SSL_set_SSL_CTX (ssl, new_ctx);
	if ((ctx == NULL) || (ctx != new_ctx)) {
		LOG_ERROR (CHEROKEE_ERROR_SSL_CHANGE_CTX, servername->buf);
		return ret_error;
	}

	/* SSL_set_SSL_CTX() does not re-apply the context options or the
	 * verification mode. Clear the options controlled per virtual
	 * server before applying the new context's bits, otherwise flags
	 * inherited from the initial context can never be removed. */
	SSL_clear_options (ssl, _cryptor_options_mask());
	SSL_set_options (ssl, SSL_CTX_get_options (ctx));
	SSL_set_verify (ssl, SSL_CTX_get_verify_mode (ctx),
	                SSL_CTX_get_verify_callback (ctx));
	SSL_set_verify_depth (ssl, _verify_depth (vsrv));

	{
		const char *ciphers = cherokee_buffer_is_empty (&vsrv->ciphers) ?
			CHEROKEE_CIPHERS_DEFAULT : vsrv->ciphers.buf;

		if (SSL_set_cipher_list (ssl, ciphers) != 1) {
			OPENSSL_LAST_ERROR (errbuf, sizeof(errbuf));
			LOG_ERROR (CHEROKEE_ERROR_SSL_CIPHER, ciphers, errbuf);
			return ret_error;
		}
	}

	return ret_ok;
}

#ifndef OPENSSL_NO_TLSEXT
static int
openssl_sni_servername_cb (SSL *ssl, int *ad, void *arg)
{
	ret_t                      ret;
	int                        re;
	const char                *servername;
	cherokee_connection_t     *conn;
	cherokee_buffer_t          tmp;
	cherokee_server_t         *srv       = SRV(arg);

	UNUSED(ad);

	/* Get the pointer to the socket
	 */
	conn = SSL_get_app_data (ssl);
	if (unlikely (conn == NULL)) {
		LOG_ERROR (CHEROKEE_ERROR_SSL_SOCKET, ssl);
		return SSL_TLSEXT_ERR_ALERT_FATAL;
	}

	cherokee_buffer_init(&tmp);

	/* Read the SNI server name
	 */
	servername = SSL_get_servername (ssl, TLSEXT_NAMETYPE_host_name);
	if (servername == NULL) {
		/* Fall back to the local address when no SNI was sent. */
		char                ip_str[CHE_INET_ADDRSTRLEN + 1];
		cherokee_sockaddr_t sa;
		socklen_t           sa_len = sizeof(sa);

		memset (&sa, 0, sizeof(sa));
		re = getsockname (SOCKET_FD(&conn->socket),
		                  (struct sockaddr *) &sa,
		                  &sa_len);

		if ((re == 0) &&
		    (cherokee_ntop (sa.sa.sa_family, (struct sockaddr *) &sa,
		                    ip_str, sizeof(ip_str) - 1) == ret_ok))
		{
			ip_str[sizeof(ip_str) - 1] = '\0';
			cherokee_buffer_add (&tmp, ip_str, strlen(ip_str));
			TRACE (ENTRIES, "No SNI: Did not provide a server name, using IP='%s' as servername.\n", ip_str);
		} else {
			TRACE (ENTRIES, "No SNI: Could not determine the local address.\n");
		}
	} else {
		cherokee_buffer_add (&tmp, servername, strlen(servername));
		TRACE (ENTRIES, "SNI: Switching to servername='%s'\n", servername);
	}

	/* Look up and change the vserver
	 */
	ret = cherokee_cryptor_libssl_find_vserver(ssl, srv, &tmp, conn);
	if (ret != ret_ok) {
		re = SSL_TLSEXT_ERR_NOACK;
	}
	else {
		re = SSL_TLSEXT_ERR_OK;
	}

	cherokee_buffer_mrproper (&tmp);
	return re;
}
#endif

#if CRYPTOR_HAS_DH && !CRYPTOR_OPENSSL_3 && !CRYPTOR_DH_AUTO
static DH *
tmp_dh_cb (SSL *ssl, int export, int keylen)
{
	UNUSED(ssl);
	UNUSED(export);

	if (keylen <= 2048)
		return dh_param_2048;

	return dh_param_4096;
}
#endif

#ifdef TRACE_ENABLED
static int
verify_trace_cb(int preverify_ok, X509_STORE_CTX *x509_store)
{
	X509 *peer_certificate = X509_STORE_CTX_get_current_cert(x509_store);
	if (peer_certificate) {
		BIO *mem = BIO_new(BIO_s_mem());

		if (mem != NULL) {
			char *ptr = NULL;
			long  len;

			if (X509_print (mem, peer_certificate) == 1) {
				len = BIO_get_mem_data(mem, &ptr);
				if ((ptr != NULL) && (len > 0)) {
					TRACE (ENTRIES, "SSL: %.*s\n", (int) len, ptr);
				}
			}
			BIO_free (mem);
		}
	}

	return preverify_ok;
}
#endif

static int
verify_tolerate_cb(int preverify_ok, X509_STORE_CTX *x509_store)
{
#ifdef TRACE_ENABLED
	verify_trace_cb(preverify_ok, x509_store);
#endif
	/* 'tolerate' requests a certificate but accepts any result. */
	return 1;
}

#if CRYPTOR_HAS_ALPN
/* ALPN protocol list in wire format, shared by the client and server
 * sides. Cherokee speaks only HTTP/1.1, so the list is fixed; offering
 * "h2" has to wait for an HTTP/2 handler.
 */
static const unsigned char alpn_protos[] = {
	8, 'h', 't', 't', 'p', '/', '1', '.', '1'
};

static int
alpn_select_cb (SSL *ssl, const unsigned char **out, unsigned char *outlen,
                const unsigned char *in, unsigned int inlen, void *arg)
{
	unsigned char *selected = NULL;

	UNUSED(ssl);
	UNUSED(arg);

	if (SSL_select_next_proto (&selected, outlen,
	                           alpn_protos, sizeof(alpn_protos),
	                           in, inlen) == OPENSSL_NPN_NEGOTIATED) {
		*out = selected;
		return SSL_TLSEXT_ERR_OK;
	}

	/* The client offered ALPN without HTTP/1.1. Refuse the handshake
	 * with no_application_protocol instead of answering in a protocol
	 * it did not offer. */
	return SSL_TLSEXT_ERR_ALERT_FATAL;
}
#endif

#if CRYPTOR_HAS_OCSP
static int
ocsp_status_cb (SSL *ssl, void *arg)
{
	return cherokee_ocsp_status ((cherokee_ocsp_t *) arg, ssl);
}
#endif

typedef struct {
	const char *password;
	size_t      length;
} key_password_t;

/* The default callback of a server or client context: never wait for a
 * terminal prompt. An encrypted key without an explicit passphrase is
 * an error, not an interactive question.
 */
static int
no_passphrase_cb (char *buf, int size, int rwflag, void *userdata)
{
	UNUSED (buf);
	UNUSED (size);
	UNUSED (rwflag);
	UNUSED (userdata);

	return 0;
}

static int
key_password_cb (char *buf, int size, int rwflag, void *userdata)
{
	key_password_t *pw = (key_password_t *) userdata;

	UNUSED (rwflag);

	if ((pw == NULL) || (pw->password == NULL) || (size <= 0) ||
	    (pw->length >= (size_t) size)) {
		return 0;
	}

	memcpy (buf, pw->password, pw->length);
	buf[pw->length] = '\0';
	return (int) pw->length;
}

/* Read a single-line passphrase file.  The file must be private to its
 * owner, regular and free of NUL bytes; one trailing CR/LF pair is
 * ignored.  The caller wipes `buf` after loading the key.  Error
 * messages never include file contents.
 */
static ret_t
read_key_password_file (const char *path, char *buf, size_t buf_size,
                        size_t *out_len, char *err, size_t err_size)
{
	struct stat  st;
	char         raw[CRYPTOR_KEY_PASSWORD_MAX + 2];
	const size_t raw_size = sizeof (raw);
	int          fd = -1;
	ssize_t      n;
	size_t       done = 0;
	size_t       len;
	ret_t        ret = ret_error;

	/* O_NONBLOCK so a FIFO cannot hang startup before S_ISREG rejects it. */
	fd = open (path, O_RDONLY | O_NONBLOCK);
	if (fd < 0) {
		snprintf (err, err_size, "%s", strerror (errno));
		goto out;
	}

	if (fstat (fd, &st) != 0) {
		snprintf (err, err_size, "%s", strerror (errno));
		goto out;
	}

	if (! S_ISREG (st.st_mode)) {
		snprintf (err, err_size, "not a regular file");
		goto out;
	}

	if ((st.st_mode & 0077) != 0) {
		snprintf (err, err_size, "permissions %04o are too open (must be owner-only)",
		          (unsigned int) (st.st_mode & 0777));
		goto out;
	}

	if (st.st_size <= 0) {
		snprintf (err, err_size, "the file is empty");
		goto out;
	}

	if ((cullong_t) st.st_size > (cullong_t) raw_size) {
		snprintf (err, err_size, "the passphrase is longer than %d bytes",
		          CRYPTOR_KEY_PASSWORD_MAX);
		goto out;
	}

	while (done < raw_size) {
		n = read (fd, raw + done, raw_size - done);
		if (n < 0) {
			if (errno == EINTR)
				continue;
			snprintf (err, err_size, "%s", strerror (errno));
			goto out;
		}
		if (n == 0)
			break;
		done += (size_t) n;
	}

	/* Catch a file that grew past the limit after fstat(). */
	if (done == raw_size) {
		char extra;

		do {
			n = read (fd, &extra, 1);
		} while ((n < 0) && (errno == EINTR));
		if (n != 0) {
			if (n > 0) {
				snprintf (err, err_size, "the passphrase is longer than %d bytes",
				          CRYPTOR_KEY_PASSWORD_MAX);
			} else {
				snprintf (err, err_size, "%s", strerror (errno));
			}
			goto out;
		}
	}

	/* One trailing newline (LF or CRLF) is optional. */
	len = done;
	if ((len > 0) && (raw[len - 1] == '\n')) {
		len--;
		if ((len > 0) && (raw[len - 1] == '\r'))
			len--;
	}

	if (len == 0) {
		snprintf (err, err_size, "the file is empty");
		goto out;
	}

	{
		size_t i;

		for (i = 0; i < len; i++) {
			if ((raw[i] == '\0') || (raw[i] == '\r') || (raw[i] == '\n')) {
				snprintf (err, err_size, "the passphrase must be a single line without NUL bytes");
				goto out;
			}
		}
	}

	if (len >= buf_size) {
		snprintf (err, err_size, "the passphrase is longer than %d bytes",
		          CRYPTOR_KEY_PASSWORD_MAX);
		goto out;
	}

	memcpy (buf, raw, len);
	buf[len] = '\0';
	*out_len = len;
	ret = ret_ok;

out:
	if (fd >= 0)
		close (fd);
	OPENSSL_cleanse (raw, sizeof (raw));
	return ret;
}

static void
warn_key_file_permissions (const char *path)
{
	struct stat st;

	if ((path == NULL) || (path[0] == '\0'))
		return;

	if ((stat (path, &st) == 0) && S_ISREG (st.st_mode) &&
	    ((st.st_mode & 0077) != 0)) {
		LOG_WARNING (CHEROKEE_ERROR_SSL_KEY_PERMS, path);
	}
}

/* Best-effort check used only after loading a key failed without a
 * configured passphrase, to tell an encrypted key apart from a corrupt
 * one.  Never logs or alters the file.
 */
static cherokee_boolean_t
key_file_looks_encrypted (const char *path)
{
	char    buf[4096];
	ssize_t n;
	int     fd;
	cherokee_boolean_t encrypted = false;

	fd = open (path, O_RDONLY | O_NONBLOCK);
	if (fd < 0)
		return false;

	do {
		n = read (fd, buf, sizeof (buf) - 1);
	} while ((n < 0) && (errno == EINTR));

	if (n > 0) {
		buf[n] = '\0';
		encrypted = (strstr (buf, "BEGIN ENCRYPTED PRIVATE KEY") != NULL) ||
		            (strstr (buf, "Proc-Type:") != NULL &&
		             strstr (buf, "ENCRYPTED") != NULL);
	}

	close (fd);
	return encrypted;
}

static void
copy_bio_text (BIO *bio, char *buf, size_t size)
{
	char *ptr;
	long  len;

	buf[0] = '\0';
	len = BIO_get_mem_data (bio, &ptr);
	if (len > 0) {
		size_t copy = (size_t) len;

		if (copy >= size)
			copy = size - 1;
		memcpy (buf, ptr, copy);
		buf[copy] = '\0';
	}
}

static void
format_x509_name (X509_NAME *name, char *buf, size_t size)
{
	BIO *bio;

	buf[0] = '\0';
	if ((name == NULL) || (size < 2))
		return;

	bio = BIO_new (BIO_s_mem ());
	if (bio == NULL)
		return;

	if (X509_NAME_print_ex (bio, name, 0, XN_FLAG_ONELINE) >= 0)
		copy_bio_text (bio, buf, size);

	BIO_free (bio);
}

static void
format_asn1_time (const ASN1_TIME *value, char *buf, size_t size)
{
	BIO *bio;

	buf[0] = '\0';
	if ((value == NULL) || (size < 2))
		return;

	bio = BIO_new (BIO_s_mem ());
	if (bio == NULL)
		return;

	if (ASN1_TIME_print (bio, value) == 1)
		copy_bio_text (bio, buf, size);

	BIO_free (bio);
}

static void
log_certificate_time_warnings (const char       *vserver_name,
                               const char       *subject,
                               const ASN1_TIME  *not_before,
                               const ASN1_TIME  *not_after,
                               cherokee_boolean_t chain)
{
	char   after[80];
	char   before[80];
	time_t soon;
	int    cmp = 0;

	format_asn1_time (not_after, after, sizeof (after));
	format_asn1_time (not_before, before, sizeof (before));

	if (not_after != NULL) {
		cmp = X509_cmp_current_time (not_after);
		if (cmp < 0) {
			if (chain) {
				LOG_WARNING (CHEROKEE_ERROR_SSL_CHAIN_CERT_EXPIRED,
				             vserver_name, subject, after);
			} else {
				LOG_WARNING (CHEROKEE_ERROR_SSL_CERT_EXPIRED,
				             vserver_name, subject, after);
			}
			return;
		}
	}

	if ((not_before != NULL) && (X509_cmp_current_time (not_before) > 0)) {
		if (chain) {
			LOG_WARNING (CHEROKEE_ERROR_SSL_CHAIN_CERT_NOT_YET_VALID,
			             vserver_name, subject, before);
		} else {
			LOG_WARNING (CHEROKEE_ERROR_SSL_CERT_NOT_YET_VALID,
			             vserver_name, subject, before);
		}
		return;
	}

	if ((! chain) && (not_after != NULL) && (cmp >= 0)) {
		soon = time (NULL) + (30 * 24 * 60 * 60);
		if (X509_cmp_time (not_after, &soon) < 0) {
			LOG_WARNING (CHEROKEE_ERROR_SSL_CERT_EXPIRING,
			             vserver_name, subject, after);
		}
	}
}

/* Report certificate problems at startup without failing the server:
 * an expired certificate must still be diagnosable through the logs.
 */
static void
log_vserver_certificate_warnings (cherokee_virtual_server_t *vsrv)
{
	const char *vserver_name;
	BIO        *bio;
	X509       *leaf;
	X509       *cert;
	cuint_t     chain_len = 0;
	char        subject[256];
	char        issuer[256];

	if (cherokee_buffer_is_empty (&vsrv->server_cert))
		return;

	vserver_name = cherokee_buffer_is_empty (&vsrv->name) ?
		"unknown" : vsrv->name.buf;

	bio = BIO_new_file (vsrv->server_cert.buf, "r");
	if (bio == NULL) {
		CLEAR_LIBSSL_ERRORS;
		return;
	}

	leaf = PEM_read_bio_X509 (bio, NULL, NULL, NULL);
	if (leaf == NULL) {
		CLEAR_LIBSSL_ERRORS;
		BIO_free (bio);
		return;
	}

	format_x509_name (X509_get_subject_name (leaf), subject, sizeof (subject));
	format_x509_name (X509_get_issuer_name (leaf), issuer, sizeof (issuer));

	log_certificate_time_warnings (vserver_name, subject,
	                               X509_get_notBefore (leaf),
	                               X509_get_notAfter (leaf),
	                               false);

	while ((cert = PEM_read_bio_X509 (bio, NULL, NULL, NULL)) != NULL) {
		char csubject[256];

		format_x509_name (X509_get_subject_name (cert), csubject, sizeof (csubject));
		log_certificate_time_warnings (vserver_name, csubject,
		                               X509_get_notBefore (cert),
		                               X509_get_notAfter (cert),
		                               true);
		chain_len++;
		X509_free (cert);
	}

	/* Reaching the end of the PEM stream queues a harmless error. */
	CLEAR_LIBSSL_ERRORS;
	BIO_free (bio);

	if ((chain_len == 0) &&
	    (X509_NAME_cmp (X509_get_subject_name (leaf),
	                    X509_get_issuer_name (leaf)) != 0)) {
		LOG_WARNING (CHEROKEE_ERROR_SSL_CERT_NO_CHAIN,
		             vserver_name, subject, issuer);
	}

	X509_free (leaf);
}

/* Load the server private key.  An encrypted key needs a passphrase
 * file, which is resolved on the stack and wiped as soon as OpenSSL has
 * read the key; the context never retains the passphrase.
 */
static ret_t
load_private_key (cherokee_cryptor_vserver_libssl_t *cryptor_vsrv,
                  cherokee_virtual_server_t          *vsrv,
                  char                               *error,
                  size_t                              error_size)
{
	char               key_password[CRYPTOR_KEY_PASSWORD_MAX + 1];
	key_password_t     password;
	cherokee_boolean_t has_password = false;
	int                rc;
	ret_t              ret;

	warn_key_file_permissions (vsrv->server_key.buf);

	TRACE(ENTRIES, "Vserver '%s'. Reading key file '%s'\n",
	      vsrv->name.buf, vsrv->server_key.buf);

	key_password[0] = '\0';
	password.password = NULL;
	password.length   = 0;

	if (! cherokee_buffer_is_empty (&vsrv->server_key_password_file)) {
		char   perr[256];
		size_t plen = 0;

		ret = read_key_password_file (vsrv->server_key_password_file.buf,
		                              key_password, sizeof (key_password),
		                              &plen, perr, sizeof (perr));
		if (ret != ret_ok) {
			OPENSSL_cleanse (key_password, sizeof (key_password));
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_KEY_PASSWORD_FILE,
			              vsrv->server_key_password_file.buf, perr);
			return ret_error;
		}

		password.password = key_password;
		password.length   = plen;
		has_password      = true;

		SSL_CTX_set_default_passwd_cb (cryptor_vsrv->context, key_password_cb);
		SSL_CTX_set_default_passwd_cb_userdata (cryptor_vsrv->context, &password);
	}

	rc = SSL_CTX_use_PrivateKey_file (cryptor_vsrv->context,
	                                  vsrv->server_key.buf, SSL_FILETYPE_PEM);

	/* The passphrase is only needed while loading the key: stop
	 * exposing it to the context and wipe the local copy. */
	SSL_CTX_set_default_passwd_cb (cryptor_vsrv->context, no_passphrase_cb);
	SSL_CTX_set_default_passwd_cb_userdata (cryptor_vsrv->context, NULL);
	OPENSSL_cleanse (key_password, sizeof (key_password));

	if (rc != 1) {
		OPENSSL_LAST_ERROR (error, error_size);
		if (! has_password &&
		    key_file_looks_encrypted (vsrv->server_key.buf)) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_KEY_PASSWORD_NEEDED,
			              vsrv->server_key.buf);
		} else {
			LOG_ERROR (CHEROKEE_ERROR_SSL_KEY,
			           vsrv->server_key.buf, error);
		}
		return ret_error;
	}

	return ret_ok;
}

static ret_t
_vserver_new (cherokee_cryptor_t          *cryp,
              cherokee_virtual_server_t   *vsrv,
              cherokee_cryptor_vserver_t **cryp_vsrv)
{
	ret_t              ret;
	int                rc;
	char               error[256];
	long               options;
	int                verify_mode = SSL_VERIFY_NONE;
#if !defined(OPENSSL_NO_EC) && OPENSSL_VERSION_NUMBER >= 0x0090800L && OPENSSL_VERSION_NUMBER < 0x10002000L
	EC_KEY *ecdh;
#endif

	CHEROKEE_NEW_STRUCT (n, cryptor_vserver_libssl);

	/* Init
	 */
	ret = cherokee_cryptor_vserver_init_base (CRYPTOR_VSRV(n));
	if (ret != ret_ok) {
		free (n);
		return ret;
	}

	CRYPTOR_VSRV(n)->free = (cryptor_vsrv_func_free_t) _vserver_free;
	n->ocsp = NULL;

	/* Init the OpenSSL context
	 */
	n->context = SSL_CTX_new (SSLv23_server_method());
	if (n->context == NULL) {
		LOG_ERROR_S(CHEROKEE_ERROR_SSL_ALLOCATE_CTX);
		goto error;
	}

	/* Never fall back to an interactive passphrase prompt. */
	SSL_CTX_set_default_passwd_cb (n->context, no_passphrase_cb);
	SSL_CTX_set_default_passwd_cb_userdata (n->context, NULL);

	/* Server-wide key-exchange groups and security level. Every TLS
	 * context gets the same values, so the SNI context switch cannot
	 * change them; there are no per-virtual-server equivalents. */
	if (apply_groups (n->context, CRYPTOR_SSL(cryp)) != ret_ok)
		goto error;
	if (apply_security_level (n->context, CRYPTOR_SSL(cryp)) != ret_ok)
		goto error;

	/* Setup DH parameters. Modern OpenSSL selects RFC 7919 groups when
	 * no explicit length is configured and takes explicit parameters as
	 * EVP_PKEY (ffdhe groups unless a custom PEM file is configured).
	 * Older OpenSSL and LibreSSL keep the legacy callback path.
	 */
#if !CRYPTOR_HAS_DH
	if ((vsrv->ssl_dh_length == 2048) || (vsrv->ssl_dh_length == 4096)) {
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_DH_UNSUPPORTED);
		goto error;
	}
	if (vsrv->ssl_dh_length != 0) {
		LOG_WARNING (CHEROKEE_ERROR_SSL_DH_LENGTH, (int) vsrv->ssl_dh_length);
	}
#elif CRYPTOR_OPENSSL_3
	if ((vsrv->ssl_dh_length == 2048) || (vsrv->ssl_dh_length == 4096)) {
		EVP_PKEY *pkey;

		if (vsrv->ssl_dh_length == 2048) {
			if (dh_param_2048 != NULL) {
				pkey = dh_param_2048;
				if (EVP_PKEY_up_ref (pkey) != 1) {
					LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
					goto error;
				}
			} else {
				pkey = get_ffdhe_param (2048);
			}
		} else {
			if (dh_param_4096 != NULL) {
				pkey = dh_param_4096;
				if (EVP_PKEY_up_ref (pkey) != 1) {
					LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
					goto error;
				}
			} else {
				pkey = get_ffdhe_param (4096);
			}
		}

		if (pkey == NULL) {
			LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
			goto error;
		}

		if (SSL_CTX_set0_tmp_dh_pkey (n->context, pkey) != 1) {
			EVP_PKEY_free (pkey);
			LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
			goto error;
		}
	} else {
		if (vsrv->ssl_dh_length != 0) {
			LOG_WARNING (CHEROKEE_ERROR_SSL_DH_LENGTH, (int) vsrv->ssl_dh_length);
		}
		if (SSL_CTX_set_dh_auto (n->context, 1) != 1) {
			LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
			goto error;
		}
	}
#else
	if ((vsrv->ssl_dh_length == 2048) || (vsrv->ssl_dh_length == 4096)) {
		DH *dh;

		if (ensure_dh_param ((int) vsrv->ssl_dh_length) != ret_ok) {
			LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
			goto error;
		}
		dh = (vsrv->ssl_dh_length == 2048) ? dh_param_2048 : dh_param_4096;
		if (SSL_CTX_set_tmp_dh (n->context, dh) != 1) {
			LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
			goto error;
		}
	} else {
		if (vsrv->ssl_dh_length != 0) {
			LOG_WARNING (CHEROKEE_ERROR_SSL_DH_LENGTH, (int) vsrv->ssl_dh_length);
		}
#if CRYPTOR_DH_AUTO
		if (SSL_CTX_set_dh_auto (n->context, 1) != 1) {
			LOG_ERROR_S (CHEROKEE_ERROR_SSL_DH);
			goto error;
		}
#else
		SSL_CTX_set_tmp_dh_callback (n->context, tmp_dh_cb);
#endif
	}
#endif

	/* Set ecliptic curve key parameters
	 */
#if !CRYPTOR_OPENSSL_MODERN
# if !defined(OPENSSL_NO_EC) && OPENSSL_VERSION_NUMBER >= 0x10002000L
	/* OpenSSL >= 1.0.2 automatically handles ECDH temporary key parameter
	 * selection. */
	SSL_CTX_set_ecdh_auto(n->context, 1);
# elif !defined(OPENSSL_NO_EC) && OPENSSL_VERSION_NUMBER >= 0x0090800L
	/* For OpenSSL < 1.0.2, ECDH temporary key parameter selection must be
	 * performed manually. Default to the NIST P-384 (secp384r1) curve
	 * to be compliant with RFC 6460 when AES-256 TLS cipher suites are in
	 * use. This does make Cherokee non-compliant with RFC 6460 when
	 * AES-128 TLS cipher suites are in use as they "MUST" support
	 * NIST P-256 (prime256v1) but only "SHOULD" support NIST P-384
	 * (secp384v1). However 99.9% of clients support both or neither.
	 */
	ecdh = EC_KEY_new_by_curve_name(NID_secp384r1);
	if (ecdh != NULL) {
		SSL_CTX_set_tmp_ecdh(n->context, ecdh);
		EC_KEY_free(ecdh);
	}
# endif
#endif

	/* Set the SSL context options. SSLv2 and SSLv3 are always disabled.
	 */
	options = _protocol_options (cryp);

#if !CRYPTOR_OPENSSL_MODERN
# if CRYPTOR_HAS_DH
	options |= SSL_OP_SINGLE_DH_USE;
# endif
# ifdef SSL_OP_SINGLE_ECDH_USE
	options |= SSL_OP_SINGLE_ECDH_USE;
# endif
#endif

#ifdef SSL_OP_CIPHER_SERVER_PREFERENCE
	if (vsrv->cipher_server_preference) {
		options |= SSL_OP_CIPHER_SERVER_PREFERENCE;
	}
#endif

#ifndef OPENSSL_NO_COMP
	if (! vsrv->ssl_compression) {
#ifndef SSL_OP_NO_COMPRESSION
# if OPENSSL_VERSION_NUMBER >= 0x00908000L
		sk_SSL_COMP_zero(SSL_COMP_get_compression_methods());
# endif
#endif
	}
#endif

	SSL_CTX_set_options (n->context, options);

	/* Set cipher list that vserver will accept. An empty value falls
	 * back to the stock secure list instead of OpenSSL's legacy default. */
	{
		const char *ciphers = cherokee_buffer_is_empty (&vsrv->ciphers) ?
			CHEROKEE_CIPHERS_DEFAULT : vsrv->ciphers.buf;

		rc = SSL_CTX_set_cipher_list (n->context, ciphers);
		if (rc != 1) {
			OPENSSL_LAST_ERROR(error, sizeof(error));
			LOG_ERROR(CHEROKEE_ERROR_SSL_CIPHER, ciphers, error);
			goto error;
		}
	}

#if CRYPTOR_HAS_TLS13
	if (! cherokee_buffer_is_empty (&cryp->ciphersuites)) {
		rc = SSL_CTX_set_ciphersuites (n->context, cryp->ciphersuites.buf);
		if (rc != 1) {
			OPENSSL_LAST_ERROR(error, sizeof(error));
			LOG_ERROR(CHEROKEE_ERROR_SSL_CIPHERSUITES,
			          cryp->ciphersuites.buf, error);
			goto error;
		}
	}
#endif

	CLEAR_LIBSSL_ERRORS;

	/* Certificate
	 */
	TRACE(ENTRIES, "Vserver '%s'. Reading certificate file '%s'\n",
	      vsrv->name.buf, vsrv->server_cert.buf);

	rc = SSL_CTX_use_certificate_chain_file (n->context, vsrv->server_cert.buf);
	if (rc != 1) {
		OPENSSL_LAST_ERROR(error, sizeof(error));
		LOG_ERROR(CHEROKEE_ERROR_SSL_CERTIFICATE,
		          vsrv->server_cert.buf, error);
		goto error;
	}

	/* Private key
	 */
	if (load_private_key (n, vsrv, error, sizeof (error)) != ret_ok)
		goto error;

	/* Check private key
	 */
	rc = SSL_CTX_check_private_key (n->context);
	if (rc != 1) {
		LOG_ERROR_S(CHEROKEE_ERROR_SSL_KEY_MATCH);
		goto error;
	}

	log_vserver_certificate_warnings (vsrv);

	if (vsrv->req_client_certs != req_client_cert_skip) {
		STACK_OF(X509_NAME) *X509_clients;

		verify_mode = SSL_VERIFY_PEER | SSL_VERIFY_CLIENT_ONCE;
		if (vsrv->req_client_certs == req_client_cert_require) {
			verify_mode |= SSL_VERIFY_FAIL_IF_NO_PEER_CERT;
		}

		/* Trusted CA certificates. 'tolerate' accepts any certificate
		 * and therefore does not need a trust store; the other two
		 * modes validate the chain and require one. */
		if (! cherokee_buffer_is_empty (&vsrv->certs_ca)) {
			rc = SSL_CTX_load_verify_locations (n->context, vsrv->certs_ca.buf, NULL);
			if (rc != 1) {
				OPENSSL_LAST_ERROR(error, sizeof(error));
				LOG_CRITICAL(CHEROKEE_ERROR_SSL_CA_READ,
				             vsrv->certs_ca.buf, error);
				goto error;
			}

			X509_clients = SSL_load_client_CA_file (vsrv->certs_ca.buf);
			if (X509_clients == NULL) {
				OPENSSL_LAST_ERROR(error, sizeof(error));
				LOG_CRITICAL (CHEROKEE_ERROR_SSL_CA_LOAD,
				              vsrv->certs_ca.buf, error);
				goto error;
			}

			CLEAR_LIBSSL_ERRORS;

			SSL_CTX_set_client_CA_list (n->context, X509_clients);
			TRACE (ENTRIES, "Setting client CA list: %s on '%s'\n", vsrv->certs_ca.buf, vsrv->name.buf);
		} else if (vsrv->req_client_certs != req_client_cert_tolerate) {
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_CLIENT_CA_NEEDED, vsrv->name.buf);
			goto error;
		}

	}

	if (vsrv->req_client_certs == req_client_cert_tolerate) {
		SSL_CTX_set_verify (n->context, verify_mode, verify_tolerate_cb);
	} else {
#ifdef TRACE_ENABLED
		SSL_CTX_set_verify (n->context, verify_mode, verify_trace_cb);
#else
		SSL_CTX_set_verify (n->context, verify_mode, NULL);
#endif
	}

	SSL_CTX_set_verify_depth (n->context, _verify_depth (vsrv));

	/* Read ahead is left off: measured over TLS it made no difference
	 * to upload, download or small-request throughput, and it makes
	 * OpenSSL pull more bytes from the socket into per-connection
	 * buffers than the application asked for.
	 */
	{
		long mode = SSL_CTX_get_mode (n->context) |
			SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER;

#ifdef SSL_MODE_RELEASE_BUFFERS
		mode |= SSL_MODE_RELEASE_BUFFERS;
#endif
		SSL_CTX_set_mode (n->context, mode);
	}

	/* Set the SSL context cache
	 */
	rc = SSL_CTX_set_session_id_context (n->context,
	                                     (unsigned char *) vsrv->name.buf,
	                                     MIN(SSL_MAX_SSL_SESSION_ID_LENGTH, (unsigned int) vsrv->name.len));
	if (rc != 1) {
		OPENSSL_LAST_ERROR(error, sizeof(error));
		LOG_ERROR (CHEROKEE_ERROR_SSL_SESSION_ID, vsrv->name.buf, error);
	}

	SSL_CTX_set_session_cache_mode (n->context, SSL_SESS_CACHE_SERVER);

	/* Bound the stateful session cache: OpenSSL allows 20480 sessions
	 * per context by default, which at roughly a kilobyte each adds up
	 * in a worker with many virtual servers.  TLS 1.3 and ticket-based
	 * TLS 1.2 resumption do not use this cache at all; 2048 entries
	 * cover the session-ID resumption of legacy clients with about two
	 * megabytes at most per virtual server.
	 */
	SSL_CTX_sess_set_cache_size (n->context, 2048);

	/* Ticket keys and the session timeout are server-wide: OpenSSL
	 * builds and reads TLS 1.3 tickets and takes the session timeout
	 * from session_ctx, which SSL_set_SSL_CTX() (SNI) does not change,
	 * so a per-virtual-server value could not take effect. */
	{
		cherokee_cryptor_libssl_t *cryp_ssl = CRYPTOR_SSL(cryp);

		SSL_CTX_set_timeout (n->context, (long) cryp_ssl->session_timeout);

#if CRYPTOR_HAS_TICKET_KEYS
		if (! cherokee_buffer_is_empty (&cryp_ssl->ticket_key_file)) {
			long key_len;

			key_len = SSL_CTX_get_tlsext_ticket_keys (n->context, NULL, 0);
			if ((key_len <= 0) ||
			    (key_len > (long) sizeof (cryp_ssl->ticket_keys)))
			{
				LOG_ERROR (CHEROKEE_ERROR_SSL_TICKET_KEY_CONFIG,
				           "the TLS library reported an unsupported ticket key length");
				goto error;
			}

			if (ensure_ticket_keys (cryp_ssl, (cuint_t) key_len) != ret_ok)
				goto error;

			if (SSL_CTX_set_tlsext_ticket_keys (n->context, cryp_ssl->ticket_keys,
			                                    (int) cryp_ssl->ticket_keys_len) != 1)
			{
				OPENSSL_LAST_ERROR (error, sizeof (error));
				LOG_ERROR (CHEROKEE_ERROR_SSL_TICKET_KEY_READ,
				           cryp_ssl->ticket_key_file.buf,
				           "cannot install the ticket keys in the TLS context");
				goto error;
			}
		}
#endif
	}


#ifndef OPENSSL_NO_TLSEXT
	/* Enable SNI
	 */
	rc = SSL_CTX_set_tlsext_servername_callback (n->context, openssl_sni_servername_cb);
	if (rc != 1) {
		OPENSSL_LAST_ERROR(error, sizeof(error));
		LOG_WARNING (CHEROKEE_ERROR_SSL_SNI, vsrv->name.buf, error);
	} else {
		rc = SSL_CTX_set_tlsext_servername_arg (n->context, VSERVER_SRV(vsrv));
		if (rc != 1) {
			OPENSSL_LAST_ERROR(error, sizeof(error));
			LOG_WARNING (CHEROKEE_ERROR_SSL_SNI, vsrv->name.buf, error);
		}
	}
#endif /* OPENSSL_NO_TLSEXT */

#if CRYPTOR_HAS_ALPN
	/* Every virtual server context installs the same callback and
	 * protocol list, so the SNI context switch cannot change the ALPN
	 * outcome and there is no per-vserver setting. */
	SSL_CTX_set_alpn_select_cb (n->context, alpn_select_cb, NULL);
#endif

#if CRYPTOR_HAS_OCSP
	if (vsrv->ssl_ocsp_stapling) {
		cherokee_server_t *srv = VSERVER_SRV(vsrv);
		const char        *responder;

		responder = cherokee_buffer_is_empty (&vsrv->ssl_ocsp_responder) ?
			NULL : vsrv->ssl_ocsp_responder.buf;

		/* Stapling is optional: if its state cannot be built the
		 * virtual server keeps serving TLS without a staple. */
		if ((srv->ocsp != NULL) &&
		    (cherokee_ocsp_new (srv->ocsp, &n->ocsp,
		                        vsrv->name.buf, vsrv->server_cert.buf,
		                        responder, vsrv->ssl_ocsp_timeout) == ret_ok))
		{
			SSL_CTX_set_tlsext_status_cb (n->context, ocsp_status_cb);
			SSL_CTX_set_tlsext_status_arg (n->context, n->ocsp);
		}
	}
#endif

	*cryp_vsrv = CRYPTOR_VSRV(n);
	return ret_ok;

error:
	if (n->ocsp != NULL) {
		cherokee_ocsp_free (n->ocsp);
		n->ocsp = NULL;
	}
	if (n->context != NULL) {
		SSL_CTX_free (n->context);
		n->context = NULL;
	}

	free (n);
	return ret_error;
}


static ret_t
socket_initialize (cherokee_cryptor_socket_libssl_t *cryp,
                   cherokee_socket_t                *socket,
                   cherokee_virtual_server_t        *vserver,
                   cherokee_connection_t            *conn)
{
	int                                re;
	char                               error[256];
	cherokee_cryptor_vserver_libssl_t *vsrv_crytor = CRYPTOR_VSRV_SSL(vserver->cryptor);

#ifdef OPENSSL_NO_TLSEXT
	char                               addr[CHE_INET_ADDRSTRLEN + 1];
#endif

	/* Set the virtual server object reference
	 */
	CRYPTOR_SOCKET(cryp)->vserver_ref = vserver;

	/* Check whether the virtual server supports SSL
	 */
	if (vserver->cryptor == NULL) {
		return ret_not_found;
	}

	if (vsrv_crytor->context == NULL) {
		return ret_not_found;
	}

	/* New session
	 */
	cryp->session = SSL_new (vsrv_crytor->context);
	if (cryp->session == NULL) {
		OPENSSL_LAST_ERROR(error, sizeof(error));
		LOG_ERROR (CHEROKEE_ERROR_SSL_CONNECTION, error);
		return ret_error;
	}

	/* Sets ssl to work in server mode
	 */
	SSL_set_accept_state (cryp->session);

	/* Set the socket file descriptor
	 */
	re = SSL_set_fd (cryp->session, socket->socket);
	if (re != 1) {
		OPENSSL_LAST_ERROR(error, sizeof(error));
		LOG_ERROR (CHEROKEE_ERROR_SSL_FD,
		           socket->socket, error);
		return ret_error;
	}

	cryp->is_pending = false;

#ifndef OPENSSL_NO_TLSEXT
	SSL_set_app_data (cryp->session, conn);
#else
	/* Attempt to determine the vserver without SNI.
	 */
	if (cherokee_socket_ntop (&conn->socket, addr, sizeof(addr) - 1) == ret_ok) {
		cherokee_buffer_t servername = CHEROKEE_BUF_INIT;

		addr[sizeof(addr) - 1] = '\0';
		cherokee_buffer_add (&servername, addr, strlen(addr));
		cherokee_cryptor_libssl_find_vserver (cryp->session, CONN_SRV(conn), &servername, conn);
		cherokee_buffer_mrproper (&servername);
	}
#endif

	return ret_ok;
}


/* Handshake failure logging: one category per common failure mode, and
 * a per-category rate limit so a client that keeps failing (or a scan)
 * cannot flood the error log.
 */
#define HANDSHAKE_LOG_BURST    10
#define HANDSHAKE_LOG_INTERVAL 60

typedef enum {
	handshake_fail_protocol = 0,
	handshake_fail_alpn,
	handshake_fail_cipher,
	handshake_fail_certificate,
	handshake_fail_eof,
	handshake_fail_other,
	handshake_fail_NUM
} handshake_fail_t;

typedef enum {
	handshake_dir_server = 0,
	handshake_dir_client,
	handshake_dir_NUM
} handshake_fail_dir_t;

static const char *handshake_fail_names[handshake_fail_NUM] = {
	"protocol",
	"alpn",
	"cipher",
	"certificate",
	"eof",
	"other"
};

typedef struct {
	time_t  window;
	cuint_t logged;
	cuint_t suppressed;
} handshake_log_state_t;

static handshake_log_state_t handshake_log[handshake_dir_NUM][handshake_fail_NUM];

#ifdef HAVE_PTHREAD
static pthread_mutex_t handshake_log_mutex = PTHREAD_MUTEX_INITIALIZER;
#endif

static void
handshake_log_lock (void)
{
#ifdef HAVE_PTHREAD
	pthread_mutex_lock (&handshake_log_mutex);
#endif
}

static void
handshake_log_unlock (void)
{
#ifdef HAVE_PTHREAD
	pthread_mutex_unlock (&handshake_log_mutex);
#endif
}

static handshake_fail_t
classify_handshake_reason (int reason)
{
	switch (reason) {
#ifdef SSL_R_UNSUPPORTED_PROTOCOL
	case SSL_R_UNSUPPORTED_PROTOCOL:
#endif
#ifdef SSL_R_VERSION_TOO_LOW
	case SSL_R_VERSION_TOO_LOW:
#endif
#ifdef SSL_R_VERSION_TOO_HIGH
	case SSL_R_VERSION_TOO_HIGH:
#endif
#ifdef SSL_R_UNKNOWN_PROTOCOL
	case SSL_R_UNKNOWN_PROTOCOL:
#endif
#ifdef SSL_R_NO_PROTOCOLS_AVAILABLE
	case SSL_R_NO_PROTOCOLS_AVAILABLE:
#endif
#ifdef SSL_R_WRONG_VERSION_NUMBER
	case SSL_R_WRONG_VERSION_NUMBER:
#endif
#ifdef SSL_R_WRONG_SSL_VERSION
	case SSL_R_WRONG_SSL_VERSION:
#endif
#ifdef SSL_R_TLSV1_ALERT_PROTOCOL_VERSION
	case SSL_R_TLSV1_ALERT_PROTOCOL_VERSION:
#endif
#ifdef SSL_R_HTTP_REQUEST
	case SSL_R_HTTP_REQUEST:
#endif
#ifdef SSL_R_HTTPS_PROXY_REQUEST
	case SSL_R_HTTPS_PROXY_REQUEST:
#endif
		return handshake_fail_protocol;

#ifdef SSL_R_NO_APPLICATION_PROTOCOL
	case SSL_R_NO_APPLICATION_PROTOCOL:
#endif
#ifdef SSL_R_TLSV1_ALERT_NO_APPLICATION_PROTOCOL
	case SSL_R_TLSV1_ALERT_NO_APPLICATION_PROTOCOL:
#endif
		return handshake_fail_alpn;

#ifdef SSL_R_NO_SHARED_CIPHER
	case SSL_R_NO_SHARED_CIPHER:
#endif
#ifdef SSL_R_NO_CIPHERS_AVAILABLE
	case SSL_R_NO_CIPHERS_AVAILABLE:
#endif
#ifdef SSL_R_WRONG_CIPHER_RETURNED
	case SSL_R_WRONG_CIPHER_RETURNED:
#endif
#ifdef SSL_R_SSLV3_ALERT_HANDSHAKE_FAILURE
	case SSL_R_SSLV3_ALERT_HANDSHAKE_FAILURE:
#endif
#ifdef SSL_R_TLSV1_ALERT_INSUFFICIENT_SECURITY
	case SSL_R_TLSV1_ALERT_INSUFFICIENT_SECURITY:
#endif
		return handshake_fail_cipher;

#ifdef SSL_R_CERTIFICATE_VERIFY_FAILED
	case SSL_R_CERTIFICATE_VERIFY_FAILED:
#endif
#ifdef SSL_R_PEER_DID_NOT_RETURN_A_CERTIFICATE
	case SSL_R_PEER_DID_NOT_RETURN_A_CERTIFICATE:
#endif
#ifdef SSL_R_BAD_CERTIFICATE
	case SSL_R_BAD_CERTIFICATE:
#endif
#ifdef SSL_R_TLSV1_ALERT_UNKNOWN_CA
	case SSL_R_TLSV1_ALERT_UNKNOWN_CA:
#endif
#ifdef SSL_R_TLSV1_ALERT_ACCESS_DENIED
	case SSL_R_TLSV1_ALERT_ACCESS_DENIED:
#endif
#ifdef SSL_R_TLSV13_ALERT_CERTIFICATE_REQUIRED
	case SSL_R_TLSV13_ALERT_CERTIFICATE_REQUIRED:
#endif
		return handshake_fail_certificate;

#ifdef SSL_R_UNEXPECTED_EOF_WHILE_READING
	case SSL_R_UNEXPECTED_EOF_WHILE_READING:
#endif
		return handshake_fail_eof;

	default:
		return handshake_fail_other;
	}
}

static void
handshake_log_failure (const char         *peer,
                       handshake_fail_dir_t dir,
                       handshake_fail_t     category,
                       const char          *detail)
{
	const char        *peer_str = ((peer != NULL) && (peer[0] != '\0')) ? peer : "-";
	cuint_t            summary  = 0;
	time_t             now;
	cherokee_boolean_t log_it   = false;

	now = time (NULL);

	handshake_log_lock ();
	{
		handshake_log_state_t *st = &handshake_log[dir][category];

		if ((st->window == 0) || (now - st->window >= HANDSHAKE_LOG_INTERVAL)) {
			summary    = st->suppressed;
			st->window = now;
			st->logged = 0;
			st->suppressed = 0;
		}

		if (st->logged < HANDSHAKE_LOG_BURST) {
			st->logged += 1;
			log_it = true;
		} else {
			st->suppressed += 1;
		}
	}
	handshake_log_unlock ();

	if (summary > 0) {
		LOG_WARNING (CHEROKEE_ERROR_SSL_HANDSHAKE_SUPPRESSED,
		             handshake_fail_names[category], (int) summary);
	}

	if (! log_it) {
		return;
	}

	switch (category) {
	case handshake_fail_protocol:
		LOG_ERROR (CHEROKEE_ERROR_SSL_HANDSHAKE_PROTOCOL, peer_str, detail);
		break;
	case handshake_fail_alpn:
		LOG_ERROR (CHEROKEE_ERROR_SSL_HANDSHAKE_ALPN, peer_str, detail);
		break;
	case handshake_fail_cipher:
		LOG_ERROR (CHEROKEE_ERROR_SSL_HANDSHAKE_CIPHER, peer_str, detail);
		break;
	case handshake_fail_certificate:
		LOG_ERROR (CHEROKEE_ERROR_SSL_HANDSHAKE_CERTIFICATE, peer_str, detail);
		break;
	case handshake_fail_eof:
		LOG_ERROR (CHEROKEE_ERROR_SSL_HANDSHAKE_EOF, peer_str, detail);
		break;
	default:
		LOG_ERROR (CHEROKEE_ERROR_SSL_HANDSHAKE, peer_str, detail);
		break;
	}
}

static void
fill_tls_group (cherokee_connection_t *conn, SSL *ssl)
{
	cherokee_buffer_clean (&conn->tls.group);

#if CRYPTOR_HAS_GROUP_NAME
	{
		const char *group = SSL_get0_group_name (ssl);
		if (group != NULL && group[0] != '\0')
			cherokee_buffer_add_va (&conn->tls.group, "%s", group);
	}
#elif CRYPTOR_HAS_NEGOTIATED_GROUP
	{
		int         nid;
		const char *group;

		nid = SSL_get_negotiated_group (ssl);
		if (nid > 0) {
			group = OBJ_nid2sn (nid);
			if (group != NULL && group[0] != '\0')
				cherokee_buffer_add_va (&conn->tls.group, "%s", group);
		}
	}
#endif

	/* The library reports the OpenSSL object names for the classic
	 * elliptic curves.  Report the spelling the group list accepts for
	 * them (P-256, P-384, P-521) and every other group verbatim.  An
	 * allocation failure leaves the buffer empty rather than a partial
	 * value, which consumers render as unknown.
	 */
	if (! cherokee_buffer_is_empty (&conn->tls.group)) {
		if (strcmp (conn->tls.group.buf, "prime256v1") == 0) {
			cherokee_buffer_clean (&conn->tls.group);
			cherokee_buffer_add_str (&conn->tls.group, "P-256");
		} else if (strcmp (conn->tls.group.buf, "secp384r1") == 0) {
			cherokee_buffer_clean (&conn->tls.group);
			cherokee_buffer_add_str (&conn->tls.group, "P-384");
		} else if (strcmp (conn->tls.group.buf, "secp521r1") == 0) {
			cherokee_buffer_clean (&conn->tls.group);
			cherokee_buffer_add_str (&conn->tls.group, "P-521");
		}
	}
}


static void
fill_tls_info (cherokee_cryptor_socket_libssl_t *cryp,
               cherokee_connection_t            *conn)
{
	SSL        *ssl = cryp->session;
	X509       *peer;
	const char *str;
	long        verify;

	if (conn == NULL) {
		return;
	}

	/* Protocol and cipher suite
	 */
	cherokee_buffer_clean (&conn->tls.protocol);
	str = SSL_get_version (ssl);
	if (str != NULL) {
		cherokee_buffer_add_va (&conn->tls.protocol, "%s", str);
	}

	cherokee_buffer_clean (&conn->tls.cipher);
	str = SSL_get_cipher_name (ssl);
	if (str != NULL) {
		cherokee_buffer_add_va (&conn->tls.cipher, "%s", str);
	}

	/* Negotiated key-exchange group
	 */
	fill_tls_group (conn, ssl);

	/* Server name requested through SNI, if any
	 */
	cherokee_buffer_clean (&conn->tls.sni);
#ifndef OPENSSL_NO_TLSEXT
	str = SSL_get_servername (ssl, TLSEXT_NAMETYPE_host_name);
	if (str != NULL) {
		cherokee_buffer_add (&conn->tls.sni, str, strlen (str));
	}
#endif

	conn->tls.session_reused = (SSL_session_reused (ssl) != 0);

	/* Client certificate and its verification result
	 */
	cherokee_buffer_clean (&conn->tls.client_verify);
	cherokee_buffer_clean (&conn->tls.client_dn);

	peer = SSL_get_peer_certificate (ssl);
	if (peer == NULL) {
		cherokee_buffer_add_str (&conn->tls.client_verify, "NONE");
		return;
	}

	verify = SSL_get_verify_result (ssl);
	if (verify == X509_V_OK) {
		cherokee_buffer_add_str (&conn->tls.client_verify, "OK");
	} else {
		cherokee_buffer_add_va (&conn->tls.client_verify, "%s",
		                        X509_verify_cert_error_string (verify));
	}

	{
		char subject[512];

		subject[0] = '\0';
		X509_NAME_oneline (X509_get_subject_name (peer), subject, sizeof (subject));
		if (subject[0] != '\0') {
			cherokee_buffer_add (&conn->tls.client_dn, subject, strlen (subject));
		}
	}

	X509_free (peer);
}


static ret_t
_socket_init_tls (cherokee_cryptor_socket_libssl_t *cryp,
                  cherokee_socket_t                *sock,
                  cherokee_virtual_server_t        *vsrv,
                  cherokee_connection_t            *conn,
                  cherokee_socket_status_t         *blocking)
{
	int   re;
	ret_t ret;
	char  peer[CHE_INET_ADDRSTRLEN + 1];

	peer[0] = '\0';
	if ((conn != NULL) &&
	    (cherokee_socket_ntop (&conn->socket, peer, sizeof (peer) - 1) != ret_ok))
	{
		peer[0] = '\0';
	}

	/* Initialize
	 */
	if (CRYPTOR_SOCKET(cryp)->initialized == false) {
		ret = socket_initialize (cryp, sock, vsrv, conn);
		if (ret != ret_ok) {
			return ret_error;
		}

		CRYPTOR_SOCKET(cryp)->initialized = true;
	}

	/* TLS Handshake
	 */
	CLEAR_LIBSSL_ERRORS;
	errno = 0;

	re = SSL_do_handshake (cryp->session);
	if (re == 0) {
		/* The TLS/SSL handshake was not successful but was
		 * shut down controlled and by the specifications of
		 * the TLS/SSL protocol.
		 */
		handshake_log_failure (peer, handshake_dir_server,
		                       handshake_fail_eof, "connection closed");
		return ret_eof;

	} else if (re <= 0) {
		int  err;
		char error[256];
		int  err_sys = errno;

		err = SSL_get_error (cryp->session, re);
		switch (err) {
		case SSL_ERROR_WANT_READ:
			*blocking = socket_reading;
			return ret_eagain;

		case SSL_ERROR_WANT_WRITE:
		case SSL_ERROR_WANT_CONNECT:
		case SSL_ERROR_WANT_ACCEPT:
			*blocking = socket_writing;
			return ret_eagain;

		case SSL_ERROR_SYSCALL: {
			char errbuf[256];

			if ((err_sys == EAGAIN) || (err_sys == EINTR)) {
				*blocking = socket_reading;
				return ret_eagain;
			}

			if (err_sys == 0) {
				snprintf (errbuf, sizeof(errbuf), "%s", "unexpected EOF");
			} else {
				snprintf (errbuf, sizeof(errbuf), "%s: %s",
				          "system error", strerror(err_sys));
			}
			CLEAR_LIBSSL_ERRORS;
			handshake_log_failure (peer, handshake_dir_server, handshake_fail_eof, errbuf);
			return ret_error;
		}

		case SSL_ERROR_ZERO_RETURN:
			handshake_log_failure (peer, handshake_dir_server,
			                       handshake_fail_eof, "connection closed");
			return ret_eof;

		case SSL_ERROR_SSL:
		default: {
			unsigned long    err_code = ERR_peek_last_error ();
			handshake_fail_t category = handshake_fail_other;

			if (err_code != 0) {
				category = classify_handshake_reason (ERR_GET_REASON (err_code));
			}

			OPENSSL_LAST_ERROR (error, sizeof (error));
			handshake_log_failure (peer, handshake_dir_server, category, error);
			return ret_error;
		}
		}
	}

	/* Record the TLS session details for logs and connection info
	 */
	fill_tls_info (cryp, conn);

	/* Report the connection details
	 */
#ifdef TRACE_ENABLED
	{
		CHEROKEE_TEMP (buf,256);
		const SSL_CIPHER *cipher = SSL_get_current_cipher (cryp->session);

		if (cipher) {
			SSL_CIPHER_description (cipher, &buf[0], buf_size-1);

			TRACE (ENTRIES, "SSL: %s, %sREUSED, Ciphers: %s\n",
			       SSL_get_version(cryp->session),
			       SSL_session_reused(cryp->session)? "" : "Not ", &buf[0]);
		}
	}
#endif

#if OPENSSL_VERSION_NUMBER < 0x10100000L
	/* Disable Ciphers renegotiation (CVE-2009-3555)
	 */
	if (cryp->session->s3) {
		cryp->session->s3->flags |= SSL3_FLAGS_NO_RENEGOTIATE_CIPHERS;
	}
#endif

	return ret_ok;
}

static ret_t
_socket_shutdown (cherokee_cryptor_socket_libssl_t *cryp,
                  cherokee_socket_status_t          *blocking)
{
	int re;
	int ssl_error;

	if (unlikely (cryp->session == NULL)) {
		return ret_ok;
	}

	/* Send a 'close_notify' SSL message. A return value of 0 means
	 * the message was sent and we do not wait for the peer's one. */
	CLEAR_LIBSSL_ERRORS;
	errno = 0;

	re = SSL_shutdown (cryp->session);
	if (re >= 0) {
		return ret_ok;
	}

	{
		int error = errno;

		ssl_error = SSL_get_error (cryp->session, re);
		switch (ssl_error) {
		case SSL_ERROR_ZERO_RETURN:
			return ret_ok;

		case SSL_ERROR_WANT_READ:
			*blocking = socket_reading;
			return ret_eagain;

		case SSL_ERROR_WANT_WRITE:
			*blocking = socket_writing;
			return ret_eagain;

		case SSL_ERROR_SYSCALL:
			CLEAR_LIBSSL_ERRORS;

			switch (error) {
			case 0:
				return ret_eof;
			case EINTR:
			case EAGAIN:
				*blocking = socket_writing;
				return ret_eagain;
			case EPIPE:
			case ECONNRESET:
			case EIO:
				return ret_eof;
			default:
				return ret_error;
			}

		default:
			CLEAR_LIBSSL_ERRORS;
			return ret_error;
		}
	}
}

static ret_t
_socket_write (cherokee_cryptor_socket_libssl_t *cryp,
               char                             *buf,
               int                               buf_len,
               size_t                           *pcnt_written,
               cherokee_socket_status_t         *blocking)
{
	int     re;
	ssize_t len;
	int     error;
	char    errbuf[256];

	*pcnt_written = 0;
	CLEAR_LIBSSL_ERRORS;
	errno = 0;

	len = SSL_write (cryp->session, buf, buf_len);
	if (likely (len > 0)) {
		*pcnt_written = (size_t) len;
		return ret_ok;
	}

	if (len == 0) {
		TRACE (ENTRIES",write", "write got %s\n", "EOF");
		return ret_eof;
	}

	/* len < 0 */
	error = errno;
	re = SSL_get_error (cryp->session, len);
	switch (re) {
	case SSL_ERROR_WANT_READ:
		*blocking = socket_reading;
		TRACE (ENTRIES",write", "write len=%d, EAGAIN (read)\n", buf_len);
		return ret_eagain;

	case SSL_ERROR_WANT_WRITE:
		*blocking = socket_writing;
		TRACE (ENTRIES",write", "write len=%d, EAGAIN (write)\n", buf_len);
		return ret_eagain;

	case SSL_ERROR_SYSCALL:
		switch (error) {
		case EINTR:
		case EAGAIN:
			*blocking = socket_writing;
			TRACE (ENTRIES",write", "write len=%d, EAGAIN\n", buf_len);
			return ret_eagain;
		case 0:
#ifdef ENOTCONN
		case ENOTCONN:
#endif
		case EPIPE:
		case ECONNRESET:
			TRACE (ENTRIES",write", "write len=%d, EOF\n", buf_len);
			return ret_eof;
		default:
			LOG_ERRNO_S (error, cherokee_err_error,
			             CHEROKEE_ERROR_SSL_SW_DEFAULT);
			return ret_error;
		}

	case SSL_ERROR_ZERO_RETURN:
		return ret_eof;

	case SSL_ERROR_SSL:
	default:
		OPENSSL_LAST_ERROR (errbuf, sizeof(errbuf));
		LOG_ERROR (CHEROKEE_ERROR_SSL_SW_ERROR,
		           SSL_get_fd(cryp->session), (int)len, errbuf);
		TRACE (ENTRIES",write", "write len=%d ERROR: %s\n", buf_len, errbuf);
		return ret_error;
	}
}


static ret_t
_socket_read (cherokee_cryptor_socket_libssl_t *cryp,
              char                             *buf,
              int                               buf_size,
              size_t                           *pcnt_read,
              cherokee_socket_status_t         *blocking)
{
	int     re;
	int     error;
	ssize_t len    = 0;
	char    errbuf[256];

	CLEAR_LIBSSL_ERRORS;

	*pcnt_read = 0;

	while (buf_size > 0) {
		errno = 0;
		len = SSL_read (cryp->session, buf, buf_size);
		if (len < 1)
			break;
		*pcnt_read += (size_t) len;
		buf += len;
		buf_size -= (int) len;
	}

	/* We have more data than buffer space. Mark the socket as
	 * having pending data. */
	cryp->is_pending = (buf_size == 0);

	if (*pcnt_read > 0) {
		return ret_ok;
	}

	if (len == 0) {
		return ret_eof;
	}

	/* len < 0 */
	error = errno;
	re = SSL_get_error (cryp->session, len);
	switch (re) {
	case SSL_ERROR_WANT_READ:
		*blocking = socket_reading;
		return ret_eagain;
	case SSL_ERROR_WANT_WRITE:
		*blocking = socket_writing;
		return ret_eagain;
	case SSL_ERROR_ZERO_RETURN:
		return ret_eof;
	case SSL_ERROR_SSL:
		OPENSSL_LAST_ERROR (errbuf, sizeof(errbuf));
		LOG_ERROR (CHEROKEE_ERROR_SSL_SR_ERROR,
		           SSL_get_fd(cryp->session), (int)len, errbuf);
		return ret_error;
	case SSL_ERROR_SYSCALL:
		switch (error) {
		case EAGAIN:
		case EINTR:
			*blocking = socket_reading;
			return ret_eagain;
		case 0:
		case EPIPE:
		case ECONNRESET:
			return ret_eof;
		default:
			LOG_ERRNO_S (error, cherokee_err_error,
			             CHEROKEE_ERROR_SSL_SR_DEFAULT);
			return ret_error;
		}
	default:
		OPENSSL_LAST_ERROR (errbuf, sizeof(errbuf));
		LOG_ERROR (CHEROKEE_ERROR_SSL_SR_ERROR,
		           SSL_get_fd(cryp->session), (int)len, errbuf);
		return ret_error;
	}
}

static int
_socket_pending (cherokee_cryptor_socket_libssl_t *cryp)
{
	if ((cryp->session != NULL) && (SSL_pending (cryp->session) > 0))
		return 1;

	return cryp->is_pending;
}

static ret_t
_socket_clean (cherokee_cryptor_socket_libssl_t *cryp_socket)
{
	cherokee_cryptor_socket_clean_base (CRYPTOR_SOCKET(cryp_socket));
	cryp_socket->is_pending = false;

	if (cryp_socket->session != NULL) {
		SSL_free (cryp_socket->session);
		cryp_socket->session = NULL;
	}

	if (cryp_socket->ssl_ctx != NULL) {
		SSL_CTX_free (cryp_socket->ssl_ctx);
		cryp_socket->ssl_ctx = NULL;
	}

	return ret_ok;
}

static ret_t
_socket_free (cherokee_cryptor_socket_libssl_t *cryp_socket)
{
	_socket_clean (cryp_socket);

	free (cryp_socket);
	return ret_ok;
}

static ret_t
_socket_new (cherokee_cryptor_libssl_t         *cryp,
             cherokee_cryptor_socket_libssl_t **cryp_socket)
{
	ret_t ret;
	CHEROKEE_NEW_STRUCT (n, cryptor_socket_libssl);

	UNUSED(cryp);

	ret = cherokee_cryptor_socket_init_base (CRYPTOR_SOCKET(n));
	if (unlikely (ret != ret_ok))
		return ret;

	/* Socket properties */
	n->session    = NULL;
	n->ssl_ctx    = NULL;
	n->is_pending = false;

	/* Virtual methods */
	CRYPTOR_SOCKET(n)->free     = (cryptor_socket_func_free_t) _socket_free;
	CRYPTOR_SOCKET(n)->clean    = (cryptor_socket_func_clean_t) _socket_clean;
	CRYPTOR_SOCKET(n)->init_tls = (cryptor_socket_func_init_tls_t) _socket_init_tls;
	CRYPTOR_SOCKET(n)->shutdown = (cryptor_socket_func_shutdown_t) _socket_shutdown;
	CRYPTOR_SOCKET(n)->read     = (cryptor_socket_func_read_t) _socket_read;
	CRYPTOR_SOCKET(n)->write    = (cryptor_socket_func_write_t) _socket_write;
	CRYPTOR_SOCKET(n)->pending  = (cryptor_socket_func_pending_t) _socket_pending;

	*cryp_socket = n;
	return ret_ok;
}

static int
client_name_is_ip (const char *name)
{
	struct in_addr  addr4;
	struct in6_addr addr6;

	if (inet_pton (AF_INET, name, &addr4) == 1) {
		return 1;
	}
	if (inet_pton (AF_INET6, name, &addr6) == 1) {
		return 1;
	}

	return 0;
}


static void
client_ctx_session_store (cherokee_cryptor_client_ctx_libssl_t *ctx,
                          SSL                                  *session)
{
#if !CRYPTOR_CLIENT_SESSION_CACHE
	/* Older OpenSSL and LibreSSL lack the manual session copy helpers;
	 * let the TLS library's internal client cache handle resumption. */
	UNUSED (ctx);
	UNUSED (session);
	return;
#else
	SSL_SESSION *sess;

	if (session == NULL) {
		return;
	}

	sess = SSL_get1_session (session);
	if (sess == NULL) {
		return;
	}

	{
		/* SSL_free() marks the session attached to the connection as not
		 * resumable, so keep an independent copy for the cache. */
		SSL_SESSION *copy = SSL_SESSION_dup (sess);

		SSL_SESSION_free (sess);
		sess = copy;
		if (sess == NULL) {
			return;
		}
	}

#if !defined(LIBRESSL_VERSION_NUMBER)
	if (! SSL_SESSION_is_resumable (sess)) {
		SSL_SESSION_free (sess);
		return;
	}
#endif

	CHEROKEE_MUTEX_LOCK (&ctx->session_mutex);
	if (ctx->session != NULL) {
		SSL_SESSION_free (ctx->session);
	}
	ctx->session = sess;
	CHEROKEE_MUTEX_UNLOCK (&ctx->session_mutex);
#endif
}


static void
client_ctx_session_apply (cherokee_cryptor_client_ctx_libssl_t *ctx,
                          SSL                                  *session)
{
#if !CRYPTOR_CLIENT_SESSION_CACHE
	UNUSED (ctx);
	UNUSED (session);
	return;
#else
	CHEROKEE_MUTEX_LOCK (&ctx->session_mutex);
	if (ctx->session != NULL) {
		SSL_set_session (session, ctx->session);
	}
	CHEROKEE_MUTEX_UNLOCK (&ctx->session_mutex);
#endif
}


static ret_t
_client_ctx_free (cherokee_cryptor_client_ctx_libssl_t *ctx)
{
	if (ctx->session != NULL) {
		SSL_SESSION_free (ctx->session);
		ctx->session = NULL;
	}

	if (ctx->context != NULL) {
		SSL_CTX_free (ctx->context);
		ctx->context = NULL;
	}

	CHEROKEE_MUTEX_DESTROY (&ctx->session_mutex);
	free (ctx);
	return ret_ok;
}


static ret_t
_client_ctx_load_ca (SSL_CTX *context, const char *ca_file)
{
	struct stat st;

	if ((ca_file == NULL) || (ca_file[0] == '\0')) {
		if (SSL_CTX_set_default_verify_paths (context) != 1) {
			return ret_error;
		}
		return ret_ok;
	}

	/* A directory is a hashed CA directory, anything else a PEM file */
	if ((stat (ca_file, &st) == 0) && S_ISDIR (st.st_mode)) {
		if (SSL_CTX_load_verify_locations (context, NULL, ca_file) != 1) {
			return ret_error;
		}
		return ret_ok;
	}

	if (SSL_CTX_load_verify_locations (context, ca_file, NULL) != 1) {
		return ret_error;
	}

	return ret_ok;
}


static ret_t
_client_ctx_new (cherokee_cryptor_t                    *cryp,
                 const cherokee_cryptor_client_props_t *props,
                 void                                  **ret_ctx)
{
	int  rc;
	char error[256];

	CHEROKEE_NEW_STRUCT (n, cryptor_client_ctx_libssl);

	n->context   = NULL;
	n->session   = NULL;
	n->verify    = props->verify;
	n->base.free = (cryptor_func_client_ctx_free_t) _client_ctx_free;
	CHEROKEE_MUTEX_INIT (&n->session_mutex, NULL);

#if !defined(LIBRESSL_VERSION_NUMBER) && (OPENSSL_VERSION_NUMBER >= 0x10100000L)
	n->context = SSL_CTX_new (TLS_client_method());
#else
	n->context = SSL_CTX_new (SSLv23_client_method());
#endif
	if (n->context == NULL) {
		OPENSSL_LAST_ERROR (error, sizeof (error));
		LOG_CRITICAL (CHEROKEE_ERROR_SSL_CREATE_CTX, error);
		goto error;
	}

	/* Same group preference, security level, protocol policy and cipher
	 * suites as the server side. */
	if (apply_groups (n->context, CRYPTOR_SSL(cryp)) != ret_ok)
		goto error;
	if (apply_security_level (n->context, CRYPTOR_SSL(cryp)) != ret_ok)
		goto error;

	SSL_CTX_set_options (n->context, _protocol_options (cryp));

	rc = SSL_CTX_set_cipher_list (n->context, CHEROKEE_CIPHERS_DEFAULT);
	if (rc != 1) {
		OPENSSL_LAST_ERROR (error, sizeof (error));
		LOG_ERROR (CHEROKEE_ERROR_SSL_CIPHER, CHEROKEE_CIPHERS_DEFAULT, error);
		goto error;
	}

#if CRYPTOR_HAS_TLS13
	if (! cherokee_buffer_is_empty (&cryp->ciphersuites)) {
		rc = SSL_CTX_set_ciphersuites (n->context, cryp->ciphersuites.buf);
		if (rc != 1) {
			OPENSSL_LAST_ERROR (error, sizeof (error));
			LOG_ERROR (CHEROKEE_ERROR_SSL_CIPHERSUITES,
			           cryp->ciphersuites.buf, error);
			goto error;
		}
	}
#endif

	/* Cherokee keeps one resumable session per source in ctx->session.
	 * On OpenSSL 1.1.1+ disable the redundant internal per-context cache,
	 * which would otherwise retain a large number of completed handshakes
	 * (up to OpenSSL's 20480-entry default).  Older OpenSSL and LibreSSL
	 * builds lack the manual session copy helpers and keep using the
	 * internal client cache for resumption.
	 */
#if CRYPTOR_CLIENT_SESSION_CACHE
	SSL_CTX_set_session_cache_mode (n->context,
	                                SSL_SESS_CACHE_CLIENT |
	                                SSL_SESS_CACHE_NO_INTERNAL_STORE);
#else
	SSL_CTX_set_session_cache_mode (n->context, SSL_SESS_CACHE_CLIENT);
#endif

	/* An encrypted private key is refused instead of prompting */
	SSL_CTX_set_default_passwd_cb (n->context, no_passphrase_cb);

	if (props->verify) {
#if OPENSSL_VERSION_NUMBER >= 0x10002000L
		SSL_CTX_set_verify (n->context, SSL_VERIFY_PEER, NULL);

		if (_client_ctx_load_ca (n->context, props->ca_file) != ret_ok) {
			OPENSSL_LAST_ERROR (error, sizeof (error));
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_CLIENT_CA,
			              ((props->ca_file != NULL) && (props->ca_file[0] != '\0')) ?
			              props->ca_file : "system default certification authorities",
			              error);
			goto error;
		}
#else
		/* Host name verification needs X509_VERIFY_PARAM_set1_host() */
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_CLIENT_VERIFY_UNSUPPORTED);
		goto error;
#endif
	}

	if ((props->client_cert != NULL) && (props->client_cert[0] != '\0')) {
		if ((props->client_key == NULL) || (props->client_key[0] == '\0')) {
			LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_CLIENT_CERT_PAIR);
			goto error;
		}

		rc = SSL_CTX_use_certificate_chain_file (n->context, props->client_cert);
		if (rc != 1) {
			OPENSSL_LAST_ERROR (error, sizeof (error));
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_CLIENT_CERT, props->client_cert, error);
			goto error;
		}

		warn_key_file_permissions (props->client_key);

		rc = SSL_CTX_use_PrivateKey_file (n->context, props->client_key, SSL_FILETYPE_PEM);
		if (rc != 1) {
			OPENSSL_LAST_ERROR (error, sizeof (error));
			LOG_CRITICAL (CHEROKEE_ERROR_SSL_CLIENT_KEY, props->client_key, error);
			goto error;
		}

		if (SSL_CTX_check_private_key (n->context) != 1) {
			LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_CLIENT_KEY_MATCH);
			goto error;
		}
	} else if ((props->client_key != NULL) && (props->client_key[0] != '\0')) {
		LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_CLIENT_CERT_PAIR);
		goto error;
	}

	*ret_ctx = CRYPTOR_CLIENT_CTX(n);
	return ret_ok;

error:
	_client_ctx_free (n);
	return ret_error;
}


static ret_t
_client_init (cherokee_cryptor_client_libssl_t       *cryp,
              const cherokee_cryptor_client_target_t *target,
              cherokee_socket_t                      *socket,
              cherokee_socket_status_t               *blocking)
{
	int   re;
	int   err;
	int   err_sys;
	char  error[256];
	SSL  *ssl = cryp->session;

	if (ssl == NULL) {
		ssl = SSL_new (cryp->ctx->context);
		if (ssl == NULL) {
			OPENSSL_LAST_ERROR (error, sizeof (error));
			LOG_ERROR (CHEROKEE_ERROR_SSL_CONNECTION, error);
			return ret_error;
		}
		cryp->session = ssl;

		re = SSL_set_fd (ssl, socket->socket);
		if (re != 1) {
			OPENSSL_LAST_ERROR (error, sizeof (error));
			LOG_ERROR (CHEROKEE_ERROR_SSL_FD, socket->socket, error);
			return ret_error;
		}

		SSL_set_connect_state (ssl);

		/* Offer HTTP/1.1 through ALPN; HTTP/2 is not implemented yet */
#if CRYPTOR_HAS_ALPN
		SSL_set_alpn_protos (ssl, alpn_protos, sizeof(alpn_protos));
#endif

		/* Peer identity: SNI for DNS names only, and host name or IP
		 * verification when the context requires it.
		 */
		if ((target != NULL) && (target->name != NULL) && (target->name[0] != '\0')) {
			if (client_name_is_ip (target->name)) {
				/* IP literals are verified by address, never sent as SNI */
#if OPENSSL_VERSION_NUMBER >= 0x10002000L
				if (cryp->ctx->verify) {
					X509_VERIFY_PARAM *param = SSL_get0_param (ssl);

					X509_VERIFY_PARAM_set_hostflags (param, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
					if (X509_VERIFY_PARAM_set1_ip_asc (param, target->name) != 1) {
						OPENSSL_LAST_ERROR (error, sizeof (error));
						LOG_ERROR (CHEROKEE_ERROR_SSL_CONNECT, error);
						return ret_error;
					}
				}
#endif
			} else {
#ifndef OPENSSL_NO_TLSEXT
				re = SSL_set_tlsext_host_name (ssl, target->name);
				if (re != 1) {
					OPENSSL_LAST_ERROR (error, sizeof (error));
					LOG_ERROR (CHEROKEE_ERROR_SSL_SNI_SRV, error);
					return ret_error;
				}
#endif
#if OPENSSL_VERSION_NUMBER >= 0x10002000L
				if (cryp->ctx->verify) {
					X509_VERIFY_PARAM *param = SSL_get0_param (ssl);

					X509_VERIFY_PARAM_set_hostflags (param, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
					if (X509_VERIFY_PARAM_set1_host (param, target->name, 0) != 1) {
						OPENSSL_LAST_ERROR (error, sizeof (error));
						LOG_ERROR (CHEROKEE_ERROR_SSL_CONNECT, error);
						return ret_error;
					}
				}
#endif
			}
		}

		/* Offer the session cached by an earlier connection, if any */
		client_ctx_session_apply (cryp->ctx, ssl);
	}

	CLEAR_LIBSSL_ERRORS;
	errno = 0;

	re = SSL_connect (ssl);
	if (re == 1) {
		return ret_ok;
	}

	err_sys = errno;
	err = SSL_get_error (ssl, re);
	switch (err) {
	case SSL_ERROR_WANT_READ:
		*blocking = socket_reading;
		return ret_eagain;

	case SSL_ERROR_WANT_WRITE:
		*blocking = socket_writing;
		return ret_eagain;

	case SSL_ERROR_ZERO_RETURN:
		handshake_log_failure (target->label, handshake_dir_client,
		                       handshake_fail_eof, "connection closed");
		return ret_eof;

	case SSL_ERROR_SYSCALL: {
		char errbuf[256];

		if ((err_sys == EAGAIN) || (err_sys == EINTR)) {
			*blocking = socket_reading;
			return ret_eagain;
		}

		if (err_sys == 0) {
			snprintf (errbuf, sizeof (errbuf), "%s", "unexpected EOF");
		} else {
			snprintf (errbuf, sizeof (errbuf), "%s: %s",
			          "system error", strerror (err_sys));
		}
		CLEAR_LIBSSL_ERRORS;
		handshake_log_failure (target->label, handshake_dir_client,
		                       handshake_fail_eof, errbuf);
		return ret_error;
	}

	case SSL_ERROR_SSL:
	default: {
		unsigned long    err_code = ERR_peek_last_error ();
		handshake_fail_t category = handshake_fail_other;

		if (err_code != 0) {
			category = classify_handshake_reason (ERR_GET_REASON (err_code));
		}

		OPENSSL_LAST_ERROR (error, sizeof (error));
		handshake_log_failure (target->label, handshake_dir_client,
		                       category, error);
		return ret_error;
	}
	}
}


static ret_t
_client_free (cherokee_cryptor_client_libssl_t *cryp)
{
	if (cryp->session != NULL) {
		/* Keep the negotiated session so the next connection to the
		 * same backend can resume it. */
		client_ctx_session_store (cryp->ctx, cryp->session);
		SSL_free (cryp->session);
		cryp->session = NULL;
	}

	free (cryp);
	return ret_ok;
}


static ret_t
_client_new (cherokee_cryptor_t         *cryp,
             void                       *client_ctx,
             cherokee_cryptor_client_t **cryp_client)
{
	ret_t ret;
	CHEROKEE_NEW_STRUCT (n, cryptor_client_libssl);

	UNUSED (cryp);

	ret = cherokee_cryptor_socket_init_base (CRYPTOR_SOCKET(n));
	if (unlikely (ret != ret_ok))
		return ret;

	/* Socket properties shared with the server-side socket objects */
	n->session    = NULL;
	n->ssl_ctx    = NULL;
	n->is_pending = false;
	n->ctx        = CRYPTOR_CLIENT_CTX_SSL (client_ctx);

	/* Socket interface */
	CRYPTOR_SOCKET(n)->shutdown = (cryptor_socket_func_shutdown_t) _socket_shutdown;
	CRYPTOR_SOCKET(n)->read     = (cryptor_socket_func_read_t) _socket_read;
	CRYPTOR_SOCKET(n)->write    = (cryptor_socket_func_write_t) _socket_write;
	CRYPTOR_SOCKET(n)->pending  = (cryptor_socket_func_pending_t) _socket_pending;
	CRYPTOR_SOCKET(n)->clean    = (cryptor_socket_func_clean_t) _socket_clean;

	/* Client */
	CRYPTOR_SOCKET(n)->free        = (cryptor_socket_func_free_t) _client_free;
	CRYPTOR_SOCKET(n)->init_client = (cryptor_client_func_init_t) _client_init;

	*cryp_client = CRYPTOR_CLIENT(n);
	return ret_ok;
}


PLUGIN_INFO_INIT (libssl,
                  cherokee_cryptor,
                  cherokee_cryptor_libssl_new,
                  NULL);


ret_t
cherokee_cryptor_libssl_new (cherokee_cryptor_libssl_t **cryp)
{
	ret_t ret;
	CHEROKEE_NEW_STRUCT (n, cryptor_libssl);

	/* Init
	 */
	ret = cherokee_cryptor_init_base (CRYPTOR(n), PLUGIN_INFO_PTR(libssl));
	if (ret != ret_ok)
		return ret;

	cherokee_buffer_init (&n->groups);
	cherokee_buffer_init (&n->providers);
	memset (n->provider_handles, 0, sizeof (n->provider_handles));
	n->security_level       = -1;
	cherokee_buffer_init (&n->ticket_key_file);
	n->ticket_key_generate = false;
	n->session_timeout     = CRYPTOR_SESSION_TIMEOUT_DEFAULT;
	n->ticket_keys_loaded  = false;

	MODULE(n)->free         = (module_func_free_t) _free;
	CRYPTOR(n)->configure   = (cryptor_func_configure_t) _configure;
	CRYPTOR(n)->vserver_new = (cryptor_func_vserver_new_t) _vserver_new;
	CRYPTOR(n)->socket_new     = (cryptor_func_socket_new_t) _socket_new;
	CRYPTOR(n)->client_new     = (cryptor_func_client_new_t) _client_new;
	CRYPTOR(n)->client_ctx_new = (cryptor_func_client_ctx_new_t) _client_ctx_new;

	*cryp = n;
	return ret_ok;
}



/* Private low-level functions for OpenSSL
 */
#if !CRYPTOR_OPENSSL_MODERN
static unsigned long
__get_thread_id (void)
{
	return (unsigned long) pthread_self();
}


static void
__lock_thread (int mode, int n, const char *file, int line)
{
	UNUSED (file);
	UNUSED (line);

	if (mode & CRYPTO_LOCK) {
		CHEROKEE_MUTEX_LOCK (&locks[n]);
	} else {
		CHEROKEE_MUTEX_UNLOCK (&locks[n]);
	}
}
#endif


/* Plug-in initialization
 */

cherokee_boolean_t PLUGIN_IS_INIT(libssl) = false;

void
PLUGIN_INIT_NAME(libssl) (cherokee_plugin_loader_t *loader)
{
	UNUSED(loader);

	/* Do not initialize the library twice
	 */
	PLUGIN_INIT_ONCE_CHECK (libssl);

	/* Init OpenSSL
	 */
#if CRYPTOR_OPENSSL_MODERN
	OPENSSL_init_ssl (OPENSSL_INIT_LOAD_SSL_STRINGS |
	                  OPENSSL_INIT_LOAD_CRYPTO_STRINGS |
	                  OPENSSL_INIT_ADD_ALL_CIPHERS |
	                  OPENSSL_INIT_ADD_ALL_DIGESTS, NULL);
#else
	OPENSSL_config(NULL);
	SSL_library_init();
	SSL_load_error_strings();
	OpenSSL_add_all_algorithms();
#endif

	/* Ensure PRNG has been seeded with enough data
	 */
	if (RAND_status() == 0) {
		LOG_WARNING_S (CHEROKEE_ERROR_SSL_NO_ENTROPY);
	}

#if !CRYPTOR_OPENSSL_MODERN
	/* Init concurrency related stuff
	 */
	if ((CRYPTO_get_id_callback()      == NULL) &&
	    (CRYPTO_get_locking_callback() == NULL))
	{
		cuint_t n;

		locks_num = CRYPTO_num_locks();
		locks     = calloc (locks_num, sizeof(*locks));
		if (locks == NULL) {
			LOG_CRITICAL_S (CHEROKEE_ERROR_SSL_LOCKS);
			return;
		}

		for (n = 0; n < locks_num; n++) {
			CHEROKEE_MUTEX_INIT (&locks[n], NULL);
		}

		CRYPTO_set_id_callback (__get_thread_id);
		CRYPTO_set_locking_callback (__lock_thread);
	}
#endif
}
