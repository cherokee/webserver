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

#if !defined (CHEROKEE_INSIDE_CHEROKEE_H) && !defined (CHEROKEE_COMPILATION)
# error "Only <cherokee/cherokee.h> can be included directly, this file may disappear or change contents."
#endif

#ifndef CHEROKEE_CRYPTOR_H
#define CHEROKEE_CRYPTOR_H

#include <cherokee/common.h>
#include <cherokee/buffer.h>
#include <cherokee/module.h>

CHEROKEE_BEGIN_DECLS

#define CHEROKEE_CIPHERS_DEFAULT "ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:DHE-RSA-AES128-GCM-SHA256:DHE-RSA-AES256-GCM-SHA384:!aNULL:!eNULL:!EXPORT:!RC4:!DES:!3DES:!MD5:!PSK:!SRP:!DSS:!aECDH"

#define CHEROKEE_CIPHERSUITES_DEFAULT "TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_128_GCM_SHA256"

/* Client (upstream) TLS settings, one set per source */
typedef struct {
	cherokee_boolean_t  verify;          /* verify the chain and the host name */
	const char         *ca_file;         /* optional CA file or directory */
	const char         *client_cert;     /* optional client certificate chain */
	const char         *client_key;      /* optional client private key */
} cherokee_cryptor_client_props_t;

/* Peer a client connection is verified against and presented to */
typedef struct {
	const char         *name;            /* DNS name or IP literal */
	const char         *label;           /* peer description for log messages */
} cherokee_cryptor_client_target_t;

/* Callback function prototipes
 */
typedef ret_t (* cryptor_func_new_t)         (void **cryp);
typedef ret_t (* cryptor_func_free_t)        (void  *cryp);
typedef ret_t (* cryptor_func_configure_t)   (void  *cryp, cherokee_config_node_t *, cherokee_server_t *);
typedef ret_t (* cryptor_func_vserver_new_t) (void  *cryp, void *vsrv, void **vserver_crypt);
typedef ret_t (* cryptor_func_socket_new_t)  (void  *cryp, void **socket_crypt);
typedef ret_t (* cryptor_func_client_new_t)  (void  *cryp, void *client_ctx, void **client_crypt);
typedef ret_t (* cryptor_func_client_ctx_new_t)  (void *cryp, const cherokee_cryptor_client_props_t *props, void **ctx);
typedef ret_t (* cryptor_func_client_ctx_free_t) (void *ctx);

/* Cryptor: Virtual server */
typedef ret_t (* cryptor_vsrv_func_free_t)      (void  *cryp);

/* Cryptor: Socket */
typedef ret_t (* cryptor_socket_func_free_t)    (void *cryp);
typedef ret_t (* cryptor_socket_func_clean_t)   (void *cryp);
typedef ret_t (* cryptor_socket_func_init_tls_t)(void *cryp, void *sock, void *vsrv, void *conn, void *blocking);
typedef ret_t (* cryptor_socket_func_shutdown_t)(void *cryp, void *blocking);
typedef ret_t (* cryptor_socket_func_read_t)    (void *cryp, char *buf, int len, size_t *re_len, void *blocking);
typedef ret_t (* cryptor_socket_func_write_t)   (void *cryp, char *buf, int len, size_t *re_len, void *blocking);
typedef int   (* cryptor_socket_func_pending_t) (void *cryp);
typedef ret_t (* cryptor_client_func_init_t)    (void *cryp, const cherokee_cryptor_client_target_t *target, void *socket, void *blocking);

/* Data types
 */
typedef struct {
	cherokee_module_t          module;
	cint_t                     timeout_handshake;
	cherokee_boolean_t         allow_TLSv1;
	cherokee_boolean_t         allow_TLSv1_1;
	cherokee_boolean_t         allow_TLSv1_2;
	cherokee_boolean_t         allow_TLSv1_3;
	cherokee_buffer_t          ciphersuites;

	/* Methods */
	cryptor_func_configure_t       configure;
	cryptor_func_vserver_new_t     vserver_new;
	cryptor_func_socket_new_t      socket_new;
	cryptor_func_client_new_t      client_new;
	cryptor_func_client_ctx_new_t  client_ctx_new;
} cherokee_cryptor_t;

typedef struct {
	/* Methods */
	cryptor_vsrv_func_free_t   free;
} cherokee_cryptor_vserver_t;

typedef struct {
	cherokee_boolean_t             initialized;
	void                          *vserver_ref;

	/* Methods */
	cryptor_socket_func_free_t     free;
	cryptor_socket_func_clean_t    clean;
	cryptor_socket_func_init_tls_t init_tls;
	cryptor_socket_func_shutdown_t shutdown;
	cryptor_socket_func_read_t     read;
	cryptor_socket_func_write_t    write;
	cryptor_socket_func_pending_t  pending;
	cryptor_client_func_init_t     init_client;
} cherokee_cryptor_socket_t;

typedef struct {
	/* Methods */
	cryptor_func_client_ctx_free_t free;
} cherokee_cryptor_client_ctx_t;

/* A client socket shares the whole socket interface (and the object
 * layout) with a server-side TLS socket, so the same read, write,
 * shutdown and pending methods serve both. */
typedef struct {
	cherokee_cryptor_socket_t      base;
} cherokee_cryptor_client_t;


#define CRYPTOR(x)        ((cherokee_cryptor_t *)(x))
#define CRYPTOR_VSRV(x)   ((cherokee_cryptor_vserver_t *)(x))
#define CRYPTOR_SOCKET(x) ((cherokee_cryptor_socket_t *)(x))
#define CRYPTOR_CLIENT(x)     ((cherokee_cryptor_client_t *)(x))
#define CRYPTOR_CLIENT_CTX(x) ((cherokee_cryptor_client_ctx_t *)(x))

/* Easy initialization
 */
#define CRYPTOR_CONF_PROTOTYPE(name)                                \
	ret_t cherokee_cryptor_ ## name ## _configure (             \
	        cherokee_config_node_t   *,                         \
	        cherokee_server_t        *,                         \
	        cherokee_module_props_t **)

#define PLUGIN_INFO_CRYPTOR_EASY_INIT(name)                         \
	CRYPTOR_CONF_PROTOTYPE(name);                               \
	                                                            \
	PLUGIN_INFO_INIT(name, cherokee_cryptor,                    \
	        (void *)cherokee_cryptor_ ## name ## _new,          \
	        (void *)NULL)

#define PLUGIN_INFO_CRYPTOR_EASIEST_INIT(name)                      \
	PLUGIN_EMPTY_INIT_FUNCTION(name)                            \
	PLUGIN_INFO_CRYPTOR_EASY_INIT(name)


/* Cryptor: Server
 */
ret_t cherokee_cryptor_init_base   (cherokee_cryptor_t          *cryp,
                                    cherokee_plugin_info_t      *info);
ret_t cherokee_cryptor_free_base   (cherokee_cryptor_t          *cryp);
ret_t cherokee_cryptor_free        (cherokee_cryptor_t          *cryp);

ret_t cherokee_cryptor_configure   (cherokee_cryptor_t          *cryp,
                                    cherokee_config_node_t      *conf,
                                    cherokee_server_t           *srv);

ret_t cherokee_cryptor_vserver_new (cherokee_cryptor_t          *cryp,
                                    void                        *vsrv,
                                    cherokee_cryptor_vserver_t **cryp_vsrv);

ret_t cherokee_cryptor_socket_new  (cherokee_cryptor_t          *cryp,
                                    cherokee_cryptor_socket_t  **cryp_sock);

ret_t cherokee_cryptor_client_new  (cherokee_cryptor_t         *cryp,
                                    void                       *client_ctx,
                                    cherokee_cryptor_client_t **cryp_client);

ret_t cherokee_cryptor_client_ctx_new  (cherokee_cryptor_t                    *cryp,
                                        const cherokee_cryptor_client_props_t *props,
                                        void                                 **ctx);
ret_t cherokee_cryptor_client_ctx_free (void *ctx);

/* Cryptor: Virtual Server
 */
ret_t cherokee_cryptor_vserver_init_base (cherokee_cryptor_vserver_t *cryp);
ret_t cherokee_cryptor_vserver_free      (cherokee_cryptor_vserver_t *cryp);

/* Cryptor: Socket
 */
ret_t cherokee_cryptor_socket_init_base   (cherokee_cryptor_socket_t *cryp);
ret_t cherokee_cryptor_socket_clean_base  (cherokee_cryptor_socket_t *cryp);

ret_t cherokee_cryptor_socket_free        (cherokee_cryptor_socket_t *cryp);
ret_t cherokee_cryptor_socket_clean       (cherokee_cryptor_socket_t *cryp);
ret_t cherokee_cryptor_socket_shutdown    (cherokee_cryptor_socket_t *cryp,
                                           void                      *blocking);
ret_t cherokee_cryptor_socket_init_tls    (cherokee_cryptor_socket_t *cryp,
                                           void                      *sock,
                                           void                      *vsrv,
                                           void                      *conn,
                                           void                      *blocking);
ret_t cherokee_cryptor_socket_read        (cherokee_cryptor_socket_t *cryp,
                                           char                      *buf,
                                           int                        buf_size,
                                           size_t                    *pcnt_read,
                                           void                      *blocking);
ret_t cherokee_cryptor_socket_write       (cherokee_cryptor_socket_t *cryp,
                                           char                      *buf,
                                           int                        buf_len,
                                           size_t                    *written,
                                           void                      *blocking);
int   cherokee_cryptor_socket_pending     (cherokee_cryptor_socket_t *cryp);

/* Cryptor: Client Socket
 */
ret_t cherokee_cryptor_client_init        (cherokee_cryptor_client_t             *cryp,
                                           const cherokee_cryptor_client_target_t *target,
                                           void                                   *socket,
                                           void                                   *blocking);

CHEROKEE_END_DECLS

#endif /* CHEROKEE_CRYPTOR_H */
