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

#ifndef CHEROKEE_CRYPTOR_LIBSSL_H
#define CHEROKEE_CRYPTOR_LIBSSL_H

#include "common.h"
#include "avl_r.h"
#include "module.h"
#include "cryptor.h"
#include "ocsp.h"
#include "plugin_loader.h"

#include <stdio.h>
#include <openssl/lhash.h>
#include <openssl/ssl.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/x509v3.h>
#include <openssl/pem.h>
#include <openssl/rand.h>
#include <openssl/conf.h>
#include <openssl/crypto.h>

#ifndef OPENSSL_NO_TLSEXT
# ifndef SSL_CTRL_SET_TLSEXT_HOSTNAME
#  define OPENSSL_NO_TLSEXT
# endif
#endif

/* Data types
 */

/* Static ticket key material: the TLS library reports its length at
 * runtime (48 bytes on OpenSSL 1.x, 3.0 and LibreSSL; 80 on OpenSSL 3.2
 * and newer).  This is the largest layout we accept. */
#define CRYPTOR_TICKET_KEY_MAX          128

/* Matches OpenSSL's own default session timeout in seconds. */
#define CRYPTOR_SESSION_TIMEOUT_DEFAULT 300

typedef struct {
	cherokee_cryptor_t          base;
	cherokee_buffer_t           groups;
	cherokee_buffer_t           providers;    /* colon-separated names */
	void                       *provider_handles[17]; /* OSSL_PROVIDER *, NULL-terminated */
	cint_t                      security_level; /* -1: TLS library default */
	cherokee_buffer_t           ticket_key_file;
	cherokee_boolean_t          ticket_key_generate;
	cuint_t                     session_timeout;
	cherokee_boolean_t          ticket_keys_loaded;
	cuint_t                     ticket_keys_len;
	unsigned char               ticket_keys[CRYPTOR_TICKET_KEY_MAX];
} cherokee_cryptor_libssl_t;

typedef struct {
	cherokee_cryptor_vserver_t  base;
	SSL_CTX                    *context;
	cherokee_ocsp_t            *ocsp;
} cherokee_cryptor_vserver_libssl_t;

typedef struct {
	cherokee_cryptor_socket_t  base;
	SSL                       *session;
	SSL_CTX                   *ssl_ctx;
	cherokee_boolean_t         is_pending;
} cherokee_cryptor_socket_libssl_t;

typedef struct {
	cherokee_cryptor_client_ctx_t  base;
	SSL_CTX                       *context;
	SSL_SESSION                   *session;
	cherokee_boolean_t             verify;
	CHEROKEE_MUTEX_T              (session_mutex);
} cherokee_cryptor_client_ctx_libssl_t;

/* The prefix must match cherokee_cryptor_socket_libssl_t so the socket
 * read, write, shutdown and pending methods work on client objects. */
typedef struct {
	cherokee_cryptor_socket_t             base;
	SSL                                  *session;
	SSL_CTX                              *ssl_ctx;
	cherokee_boolean_t                    is_pending;
	cherokee_cryptor_client_ctx_libssl_t *ctx;
} cherokee_cryptor_client_libssl_t;

#define OPENSSL_LAST_ERROR(errbuf, size)                        \
	do {                                                    \
		unsigned long n;                                \
		snprintf ((errbuf), (size), "%s", "unknown");   \
		while ((n = ERR_get_error()) != 0) {            \
			ERR_error_string_n (n, (errbuf), (size)); \
		}                                               \
	} while (0)

#define CRYPTOR_SSL(x)      ((cherokee_cryptor_libssl_t *)(x))
#define CRYPTOR_VSRV_SSL(x) ((cherokee_cryptor_vserver_libssl_t *)(x))
#define CRYPTOR_SOCK_SSL(x) ((cherokee_cryptor_socket_libssl_t *)(x))
#define CRYPTOR_CLIENT_CTX_SSL(x) ((cherokee_cryptor_client_ctx_libssl_t *)(x))

/* Methods
 */
void PLUGIN_INIT_NAME(libssl) (cherokee_plugin_loader_t *loader);

ret_t cherokee_cryptor_libssl_new (cherokee_cryptor_libssl_t **encoder);

#endif /* CHEROKEE_CRYPTOR_LIBSSL_H */
