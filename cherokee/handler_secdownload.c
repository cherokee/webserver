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

#include "common-internal.h"
#include "handler_secdownload.h"
#include "connection-protected.h"
#include "sha512.h"
#include "util.h"

#include <limits.h>

#define ENTRIES "handler,secdownload"

#define SECD_TOKEN_PARAM  "secdownload"
#define SECD_CANON_PREFIX "secdownload-v1\n"
#define SECD_MAC_HEX_LEN  (2 * SHA512_DIGEST_LENGTH)

static ret_t
parse_max_lifetime (const char *str, cuint_t *out)
{
	unsigned long v = 0;
	const char   *p;

	if ((str == NULL) || (*str == '\0'))
		return ret_error;

	for (p = str; *p != '\0'; p++) {
		unsigned int d;

		if ((*p < '0') || (*p > '9'))
			return ret_error;

		d = (unsigned int)(*p - '0');
		if (v > ((2147483647UL - d) / 10))
			return ret_error;

		v = (v * 10) + d;
	}

	*out = (cuint_t) v;
	return ret_ok;
}


ret_t
cherokee_handler_secdownload_props_free (cherokee_handler_secdownload_props_t *props)
{
	if (props->props_file != NULL) {
		cherokee_handler_file_props_free (props->props_file);
		props->props_file = NULL;
	}

	cherokee_buffer_mrproper (&props->secret);
	cherokee_buffer_mrproper (&props->secret_previous);

	return cherokee_handler_props_free_base (HANDLER_PROPS(props));
}


ret_t
cherokee_handler_secdownload_configure (cherokee_config_node_t   *conf,
                                        cherokee_server_t        *srv,
                                        cherokee_module_props_t **_props)
{
	ret_t                                 ret;
	cherokee_config_node_t               *node;
	cherokee_handler_secdownload_props_t *props;

	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, handler_secdownload_props);

		cherokee_handler_props_init_base (HANDLER_PROPS(n),
		     MODULE_PROPS_FREE(cherokee_handler_secdownload_props_free));

		cherokee_buffer_init (&n->secret);
		cherokee_buffer_init (&n->secret_previous);
		n->props_file   = NULL;
		n->max_lifetime = 0;

		*_props = MODULE_PROPS(n);
	}

	props = PROP_SECDOWN(*_props);

	/* Parse 'file' parameters
	 */
	if (props->props_file != NULL) {
		cherokee_handler_file_props_free (props->props_file);
		props->props_file = NULL;
	}

	ret = cherokee_handler_file_configure (conf, srv, (cherokee_module_props_t **)&props->props_file);
	if ((ret != ret_ok) && (ret != ret_deny))
		return ret;

	/* Properties
	 */
	/* The configuration reader rejects empty values, but keep the checks
	 * defensive for programmatically built configuration trees.
	 */
	cherokee_buffer_clean (&props->secret);
	ret = cherokee_config_node_copy (conf, "secret", &props->secret);
	if ((ret != ret_ok) || cherokee_buffer_is_empty (&props->secret)) {
		LOG_CRITICAL_S (CHEROKEE_ERROR_HANDLER_SECDOWN_SECRET);
		return ret_error;
	}

	cherokee_buffer_clean (&props->secret_previous);
	ret = cherokee_config_node_get (conf, "secret_previous", &node);
	if (ret == ret_ok) {
		if (cherokee_buffer_is_empty (&node->val)) {
			LOG_CRITICAL_S (CHEROKEE_ERROR_HANDLER_SECDOWN_SECRET_PREVIOUS);
			return ret_error;
		}

		ret = cherokee_buffer_add_buffer (&props->secret_previous, &node->val);
		if (ret != ret_ok)
			return ret;
	} else if (ret != ret_not_found) {
		return ret_error;
	}

	props->max_lifetime = 0;
	ret = cherokee_config_node_get (conf, "max_lifetime", &node);
	if (ret == ret_ok) {
		if (! cherokee_buffer_is_empty (&node->val)) {
			ret = parse_max_lifetime (node->val.buf, &props->max_lifetime);
			if (ret != ret_ok) {
				LOG_CRITICAL (CHEROKEE_ERROR_HANDLER_SECDOWN_MAX_LIFETIME,
				              node->val.buf ? node->val.buf : "");
				return ret_error;
			}
		}
	} else if (ret != ret_not_found) {
		return ret_error;
	}

	return ret_ok;
}


static int
hex_nibble_lower (char c)
{
	if ((c >= '0') && (c <= '9'))
		return c - '0';
	if ((c >= 'a') && (c <= 'f'))
		return c - 'a' + 10;
	return -1;
}


static ret_t
get_token_arg (cherokee_connection_t *conn,
               const char            **val,
               cuint_t                *val_len)
{
	const char *buf = conn->query_string.buf;
	cuint_t     len = conn->query_string.len;
	cuint_t     pos = 0;
	ret_t       ret = ret_not_found;

	if ((buf == NULL) || (len == 0))
		return ret_not_found;

	while (pos < len) {
		cuint_t start = pos;
		cuint_t end   = pos;
		cuint_t eq;
		cuint_t key_len;

		while ((end < len) && (buf[end] != '&'))
			end++;

		eq = start;
		while ((eq < end) && (buf[eq] != '='))
			eq++;

		if (eq < end) {
			key_len = eq - start;
			if ((key_len == (sizeof(SECD_TOKEN_PARAM) - 1)) &&
			    (memcmp (buf + start, SECD_TOKEN_PARAM, key_len) == 0))
			{
				if (ret == ret_ok)
					return ret_error; /* duplicate */

				*val     = buf + eq + 1;
				*val_len = end - (eq + 1);
				ret      = ret_ok;
			}
		}

		pos = end;
		if ((pos < len) && (buf[pos] == '&'))
			pos++;
	}

	return ret;
}


static ret_t
parse_token (const char            *val,
             cuint_t                val_len,
             char                 **expires_str,
             cuint_t               *expires_len,
             time_t                *expires_out,
             unsigned char          mac[SHA512_DIGEST_LENGTH])
{
	const char        *dot;
	cuint_t            i;
	cuint_t            exp_len;
	cuint_t            mac_len;
	time_t             expires;
	unsigned long long v;

	if ((val == NULL) || (val_len == 0))
		return ret_error;

	dot = memchr (val, '.', val_len);
	if (dot == NULL)
		return ret_error;

	exp_len = (cuint_t)(dot - val);
	mac_len = val_len - exp_len - 1;

	if ((exp_len == 0) || (exp_len > 20))
		return ret_error;
	if ((exp_len > 1) && (val[0] == '0'))
		return ret_error;

	/* No extra dot is allowed in the MAC section. */
	if (memchr (dot + 1, '.', mac_len) != NULL)
		return ret_error;

	v = 0;
	for (i = 0; i < exp_len; i++) {
		unsigned int d;
		char         c = val[i];

		if ((c < '0') || (c > '9'))
			return ret_error;

		d = (unsigned int)(c - '0');
		if (v > (ULLONG_MAX - d) / 10)
			return ret_error;
		v = v * 10 + d;
	}

	if (v > (unsigned long long) LLONG_MAX)
		return ret_error;

	expires = (time_t) v;
	if ((unsigned long long) expires != v)
		return ret_error;

	if (mac_len != SECD_MAC_HEX_LEN)
		return ret_error;

	for (i = 0; i < SHA512_DIGEST_LENGTH; i++) {
		int hi = hex_nibble_lower (dot[1 + (i * 2)]);
		int lo = hex_nibble_lower (dot[2 + (i * 2)]);

		if ((hi < 0) || (lo < 0))
			return ret_error;

		mac[i] = (unsigned char)((hi << 4) | lo);
	}

	*expires_str = (char *) val;
	*expires_len = exp_len;
	*expires_out = expires;

	return ret_ok;
}


static int
mac_equal (const unsigned char *a, const unsigned char *b, size_t len)
{
	size_t        i;
	unsigned char diff = 0;

	for (i = 0; i < len; i++)
		diff |= (unsigned char)(a[i] ^ b[i]);

	return diff == 0;
}


static ret_t
verify_mac (cherokee_handler_secdownload_props_t *props,
            cherokee_buffer_t                     *canonical,
            const unsigned char                   *presented)
{
	int           matched;
	unsigned char computed[SHA512_DIGEST_LENGTH];

	cherokee_hmac_sha512 ((const unsigned char *) props->secret.buf,
	                      props->secret.len,
	                      canonical->buf, canonical->len,
	                      computed);

	matched = mac_equal (computed, presented, SHA512_DIGEST_LENGTH);

	if (! cherokee_buffer_is_empty (&props->secret_previous)) {
		unsigned char previous[SHA512_DIGEST_LENGTH];

		cherokee_hmac_sha512 ((const unsigned char *) props->secret_previous.buf,
		                      props->secret_previous.len,
		                      canonical->buf, canonical->len,
		                      previous);

		matched |= mac_equal (previous, presented, SHA512_DIGEST_LENGTH);
	}

	return matched ? ret_ok : ret_error;
}


ret_t
cherokee_handler_secdownload_new (cherokee_handler_t     **hdl,
                                  void                    *cnt,
                                  cherokee_module_props_t *props)
{
	ret_t                                 ret;
	const char                           *token;
	cuint_t                               token_len;
	char                                 *expires_str;
	cuint_t                               expires_len;
	time_t                                expires;
	time_t                                now;
	unsigned char                         presented[SHA512_DIGEST_LENGTH];
	cherokee_handler_secdownload_props_t *sprops;
	cherokee_connection_t                *conn = CONN(cnt);
	cherokee_buffer_t                     canonical = CHEROKEE_BUF_INIT;

	sprops = PROP_SECDOWN(props);

	/* OPTIONS is handled without a token so CORS preflight requests work.
	 * The file handler does not touch the filesystem for OPTIONS requests.
	 */
	if (conn->header.method == http_options) {
		return cherokee_handler_file_new (hdl, cnt, MODULE_PROPS(sprops->props_file));
	}

	if ((conn->header.method != http_get) &&
	    (conn->header.method != http_head))
	{
		conn->error_code = http_method_not_allowed;
		return ret_error;
	}

	/* Token */
	ret = get_token_arg (conn, &token, &token_len);
	if (ret != ret_ok) {
		TRACE(ENTRIES, "Missing or duplicated secdownload token\n");
		conn->error_code = http_not_found;
		return ret_error;
	}

	ret = parse_token (token, token_len,
	                   &expires_str, &expires_len,
	                   &expires, presented);
	if (ret != ret_ok) {
		TRACE(ENTRIES, "Malformed secdownload token\n");
		conn->error_code = http_not_found;
		return ret_error;
	}

	/* Expiration */
	now = cherokee_bogonow_now;
	if (now > expires) {
		TRACE(ENTRIES, "Token expired (expires=%lld, now=%lld)\n",
		      (long long) expires, (long long) now);
		conn->error_code = http_gone;
		return ret_error;
	}

	if ((sprops->max_lifetime > 0) &&
	    ((unsigned long long)(expires - now) > (unsigned long long) sprops->max_lifetime))
	{
		TRACE(ENTRIES, "Token lifetime exceeds max_lifetime (expires=%lld, now=%lld)\n",
		      (long long) expires, (long long) now);
		conn->error_code = http_access_denied;
		return ret_error;
	}

	/* Canonical input: "secdownload-v1\n" METHOD "\n" EXPIRES "\n" PATH
	 * PATH is the full URL request path. When the rule defines a custom
	 * document root the matched web directory prefix has already been
	 * removed from conn->request, so it is prepended here again.
	 */
	ret = cherokee_buffer_add_str (&canonical, SECD_CANON_PREFIX);
	if (ret == ret_ok)
		ret = cherokee_buffer_add_str (&canonical, "GET");
	if (ret == ret_ok)
		ret = cherokee_buffer_add_str (&canonical, "\n");
	if (ret == ret_ok)
		ret = cherokee_buffer_add (&canonical, expires_str, expires_len);
	if (ret == ret_ok)
		ret = cherokee_buffer_add_str (&canonical, "\n");
	if ((ret == ret_ok) &&
	    cherokee_connection_use_webdir (conn) &&
	    (conn->web_directory.len > 1))
		ret = cherokee_buffer_add_buffer (&canonical, &conn->web_directory);
	if (ret == ret_ok)
		ret = cherokee_buffer_add_buffer (&canonical, &conn->request);

	if (unlikely (ret != ret_ok)) {
		cherokee_buffer_mrproper (&canonical);
		TRACE(ENTRIES, "Could not build canonical input\n");
		conn->error_code = http_internal_error;
		return ret_error;
	}

	ret = verify_mac (sprops, &canonical, presented);
	cherokee_buffer_mrproper (&canonical);

	if (unlikely (ret != ret_ok)) {
		TRACE(ENTRIES, "Signature mismatch (path='%.*s', expires='%.*s')\n",
		      (int) conn->request.len, conn->request.buf ? conn->request.buf : "",
		      (int) expires_len, expires_str);
		conn->error_code = http_access_denied;
		return ret_error;
	}

	/* Instance the File handler
	 */
	return cherokee_handler_file_new (hdl, cnt, MODULE_PROPS(sprops->props_file));
}


/* Library init function
 */
static cherokee_boolean_t _secdownload_is_init = false;

void
PLUGIN_INIT_NAME(secdownload) (cherokee_plugin_loader_t *loader)
{
	if (_secdownload_is_init) return;
	_secdownload_is_init = true;

	/* Load the dependences
	 */
	cherokee_plugin_loader_load (loader, "file");
}

PLUGIN_INFO_HANDLER_EASY_INIT (secdownload, http_get | http_head | http_options);
