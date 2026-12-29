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
#include "encoder_zstd.h"
#include "plugin_loader.h"
#include "util.h"

#define ENTRIES "encoder,zstd"


/* Plug-in initialization
 */
PLUGIN_INFO_ENCODER_EASIEST_INIT (zstd);


static ret_t
props_free (cherokee_encoder_zstd_t *props)
{
	return cherokee_encoder_props_free_base (ENCODER_PROPS(props));
}

ret_t
cherokee_encoder_zstd_configure (cherokee_config_node_t   *config,
                                 cherokee_server_t        *srv,
                                 cherokee_module_props_t **_props)
{
	ret_t                          ret;
	cherokee_list_t               *i;
	cherokee_encoder_zstd_props_t *props;
	int                            value;

	UNUSED(srv);

	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, encoder_zstd_props);

		cherokee_encoder_props_init_base (ENCODER_PROPS(n),
		                                  MODULE_PROPS_FREE(props_free));

		n->level = 3;
		*_props = MODULE_PROPS(n);
	}

	props = PROP_ZSTD(*_props);
	props->base.priority = CHEROKEE_ENCODER_PRIORITY_ZSTD;

	cherokee_config_node_foreach (i, config) {
		cherokee_config_node_t *subconf = CONFIG_NODE(i);

		if (equal_buf_str (&subconf->key, "level")) {
			ret = cherokee_atoi (subconf->val.buf, &value);
			if (unlikely ((ret != ret_ok) ||
			              (value < ZSTD_minCLevel ()) ||
			              (value > ZSTD_maxCLevel ())))
			{
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_ZSTD_LEVEL,
				           subconf->val.buf ? subconf->val.buf : "");
				return ret_error;
			}
			props->level = value;
		}
	}

	return cherokee_encoder_configure (config, srv, _props);
}


ret_t
cherokee_encoder_zstd_new (cherokee_encoder_zstd_t **encoder,
                           cherokee_encoder_props_t *props)
{
	CHEROKEE_NEW_STRUCT (n, encoder_zstd);

	cherokee_encoder_init_base (ENCODER(n), PLUGIN_INFO_PTR(zstd), props);

	MODULE(n)->init         = (encoder_func_init_t) cherokee_encoder_zstd_init;
	MODULE(n)->free         = (module_func_free_t) cherokee_encoder_zstd_free;
	ENCODER(n)->add_headers = (encoder_func_add_headers_t) cherokee_encoder_zstd_add_headers;
	ENCODER(n)->encode      = (encoder_func_encode_t) cherokee_encoder_zstd_encode;
	ENCODER(n)->sync_flush  = (encoder_func_sync_flush_t) cherokee_encoder_zstd_sync_flush;
	ENCODER(n)->flush       = (encoder_func_flush_t) cherokee_encoder_zstd_flush;

	n->state    = NULL;
	n->finished = false;

	*encoder = n;
	return ret_ok;
}


ret_t
cherokee_encoder_zstd_free (cherokee_encoder_zstd_t *encoder)
{
	if (encoder->state != NULL) {
		ZSTD_freeCCtx (encoder->state);
		encoder->state = NULL;
	}

	free (encoder);
	return ret_ok;
}


ret_t
cherokee_encoder_zstd_add_headers (cherokee_encoder_zstd_t *encoder,
                                   cherokee_buffer_t       *buf)
{
	ret_t ret;

	UNUSED(encoder);

	ret = cherokee_buffer_ensure_addlen (buf, 32);
	if (unlikely (ret != ret_ok)) {
		return ret;
	}

	return cherokee_buffer_add_str (buf, "Content-Encoding: zstd"CRLF);
}


ret_t
cherokee_encoder_zstd_init (cherokee_encoder_zstd_t *encoder,
                            cherokee_connection_t   *conn)
{
	size_t zret;

	UNUSED(conn);

	encoder->state = ZSTD_createCCtx ();
	if (unlikely (encoder->state == NULL)) {
		LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_ZSTD_INIT);
		return ret_error;
	}

	zret = ZSTD_CCtx_setParameter (encoder->state,
	                               ZSTD_c_compressionLevel,
	                               ENC_ZSTD_PROP(encoder)->level);
	if (unlikely (ZSTD_isError (zret))) {
		LOG_ERROR (CHEROKEE_ERROR_ENCODER_ZSTD_ENCODE,
		           ZSTD_getErrorName (zret));

		ZSTD_freeCCtx (encoder->state);
		encoder->state = NULL;
		return ret_error;
	}

	encoder->finished = false;
	return ret_ok;
}


static ret_t
do_encode (cherokee_encoder_zstd_t *encoder,
           cherokee_buffer_t       *in,
           cherokee_buffer_t       *out,
           ZSTD_EndDirective        op)
{
	ZSTD_inBuffer zin;

	if (encoder->finished) {
		return (in->len > 0) ? ret_error : ret_ok;
	}

	if (unlikely (encoder->state == NULL)) {
		return ret_error;
	}

	zin.src  = in->buf;
	zin.size = in->len;
	zin.pos  = 0;

	for (;;) {
		cchar_t         buf[DEFAULT_READ_SIZE];
		ZSTD_outBuffer  zout;
		size_t          zret;
		ret_t           ret;

		zout.dst  = buf;
		zout.size = sizeof(buf);
		zout.pos  = 0;

		zret = ZSTD_compressStream2 (encoder->state, &zout, &zin, op);
		if (unlikely (ZSTD_isError (zret))) {
			LOG_ERROR (CHEROKEE_ERROR_ENCODER_ZSTD_ENCODE,
			           ZSTD_getErrorName (zret));
			return ret_error;
		}

		if (zout.pos > 0) {
			ret = cherokee_buffer_add (out, buf, zout.pos);
			if (unlikely (ret != ret_ok)) {
				return ret;
			}
		}

		if (op == ZSTD_e_end) {
			if (zret == 0) {
				encoder->finished = true;
				return ret_ok;
			}
			continue;
		}

		if ((zin.pos < zin.size) || (zret > 0)) {
			if ((zin.pos >= zin.size) && (zret > 0) &&
			    (zout.pos == 0) && (zout.size == sizeof(buf)))
			{
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_ZSTD_ENCODE,
				           "stream made no progress");
				return ret_error;
			}
			continue;
		}

		return ret_ok;
	}
}


ret_t
cherokee_encoder_zstd_encode (cherokee_encoder_zstd_t *encoder,
                              cherokee_buffer_t       *in,
                              cherokee_buffer_t       *out)
{
	return do_encode (encoder, in, out, ZSTD_e_continue);
}


ret_t
cherokee_encoder_zstd_sync_flush (cherokee_encoder_zstd_t *encoder,
                                  cherokee_buffer_t       *in,
                                  cherokee_buffer_t       *out)
{
	return do_encode (encoder, in, out, ZSTD_e_flush);
}


ret_t
cherokee_encoder_zstd_flush (cherokee_encoder_zstd_t *encoder,
                             cherokee_buffer_t       *in,
                             cherokee_buffer_t       *out)
{
	return do_encode (encoder, in, out, ZSTD_e_end);
}
