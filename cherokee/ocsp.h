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

#if !defined (CHEROKEE_INSIDE_CHEROKEE_H) && !defined (CHEROKEE_COMPILATION)
# error "Only <cherokee/cherokee.h> can be included directly, this file may disappear or change contents."
#endif

#ifndef CHEROKEE_OCSP_H
#define CHEROKEE_OCSP_H

#include <cherokee/common.h>

CHEROKEE_BEGIN_DECLS

/* Default request timeout, in seconds, when ssl_ocsp_stapling_timeout
 * is not configured. */
#define CHEROKEE_OCSP_TIMEOUT_DEFAULT 10

typedef struct cherokee_ocsp      cherokee_ocsp_t;
typedef struct cherokee_ocsp_pool cherokee_ocsp_pool_t;

/* One pool per server process.  It holds the OCSP state of every
 * virtual server with stapling enabled and drives all the refreshes
 * from the server's main loop; it never blocks a connection thread.
 */
ret_t cherokee_ocsp_pool_new     (cherokee_ocsp_pool_t **pool);
void  cherokee_ocsp_pool_free    (cherokee_ocsp_pool_t  *pool);

/* Advance the state machines.  Called from the server loop on every
 * step; it only performs I/O when a refresh is in flight or due.
 */
void  cherokee_ocsp_pool_tick    (cherokee_ocsp_pool_t  *pool);

/* Milliseconds until the loop should wake again for OCSP work, or
 * INT_MAX when nothing is scheduled.
 */
int   cherokee_ocsp_pool_next_ms (cherokee_ocsp_pool_t  *pool);

/* Per virtual server state.  `cert_file` is the PEM certificate chain
 * served for the virtual server, `responder` an optional http:// URL
 * (the certificate AIA OCSP URI is used when it is NULL or empty) and
 * `timeout` the request timeout in seconds.
 */
ret_t cherokee_ocsp_new          (cherokee_ocsp_pool_t *pool,
                                  cherokee_ocsp_t     **ocsp,
                                  const char           *name,
                                  const char           *cert_file,
                                  const char           *responder,
                                  cuint_t               timeout);
void  cherokee_ocsp_free         (cherokee_ocsp_t      *ocsp);

/* TLS Certificate Status request callback body.  `ssl` is the OpenSSL
 * SSL object of the handshake asking for a staple; it is opaque here so
 * the rest of the server does not depend on OpenSSL headers.  Returns
 * the value the callback has to return (0 when a staple was set, a
 * non-zero SSL_TLSEXT_ERR_* value when there is nothing to staple).
 */
int   cherokee_ocsp_status       (cherokee_ocsp_t      *ocsp,
                                  void                 *ssl);

CHEROKEE_END_DECLS

#endif /* CHEROKEE_OCSP_H */
