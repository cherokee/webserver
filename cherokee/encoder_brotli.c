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
#include "encoder_brotli.h"
#include "plugin_loader.h"
#include "util.h"

#define ENTRIES "encoder,brotli"


/* Plug-in initialization
 */
PLUGIN_INFO_ENCODER_EASIEST_INIT (brotli);


static ret_t
props_free (cherokee_encoder_brotli_t *props)
{
	return cherokee_encoder_props_free_base (ENCODER_PROPS(props));
}

ret_t
cherokee_encoder_brotli_configure (cherokee_config_node_t   *config,
                                   cherokee_server_t        *srv,
                                   cherokee_module_props_t **_props)
{
	ret_t                            ret;
	cherokee_list_t                 *i;
	cherokee_encoder_brotli_props_t *props;
	int                              value;

	UNUSED(srv);

	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, encoder_brotli_props);

		cherokee_encoder_props_init_base (ENCODER_PROPS(n),
		                                  MODULE_PROPS_FREE(props_free));

		n->quality = 5;
		n->lgwin   = 22;
		*_props = MODULE_PROPS(n);
	}

	props = PROP_BROTLI(*_props);
	props->base.priority = CHEROKEE_ENCODER_PRIORITY_BROTLI;

	cherokee_config_node_foreach (i, config) {
		cherokee_config_node_t *subconf = CONFIG_NODE(i);

		if (equal_buf_str (&subconf->key, "quality")) {
			ret = cherokee_atoi (subconf->val.buf, &value);
			if (unlikely ((ret != ret_ok) || (value < 0) || (value > 11))) {
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_BROTLI_QUALITY,
				           subconf->val.buf ? subconf->val.buf : "");
				return ret_error;
			}
			props->quality = value;

		} else if (equal_buf_str (&subconf->key, "lgwin")) {
			ret = cherokee_atoi (subconf->val.buf, &value);
			if (unlikely ((ret != ret_ok) || (value < 10) || (value > 24))) {
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_BROTLI_LGWIN,
				           subconf->val.buf ? subconf->val.buf : "");
				return ret_error;
			}
			props->lgwin = value;
		}
	}

	return cherokee_encoder_configure (config, srv, _props);
}


ret_t
cherokee_encoder_brotli_new (cherokee_encoder_brotli_t **encoder,
                             cherokee_encoder_props_t  *props)
{
	CHEROKEE_NEW_STRUCT (n, encoder_brotli);

	cherokee_encoder_init_base (ENCODER(n), PLUGIN_INFO_PTR(brotli), props);

	MODULE(n)->init         = (encoder_func_init_t) cherokee_encoder_brotli_init;
	MODULE(n)->free         = (module_func_free_t) cherokee_encoder_brotli_free;
	ENCODER(n)->add_headers = (encoder_func_add_headers_t) cherokee_encoder_brotli_add_headers;
	ENCODER(n)->encode      = (encoder_func_encode_t) cherokee_encoder_brotli_encode;
	ENCODER(n)->sync_flush  = (encoder_func_sync_flush_t) cherokee_encoder_brotli_sync_flush;
	ENCODER(n)->flush       = (encoder_func_flush_t) cherokee_encoder_brotli_flush;

	n->state    = NULL;
	n->finished = false;

	*encoder = n;
	return ret_ok;
}


ret_t
cherokee_encoder_brotli_free (cherokee_encoder_brotli_t *encoder)
{
	if (encoder->state != NULL) {
		BrotliEncoderDestroyInstance (encoder->state);
		encoder->state = NULL;
	}

	free (encoder);
	return ret_ok;
}


ret_t
cherokee_encoder_brotli_add_headers (cherokee_encoder_brotli_t *encoder,
                                     cherokee_buffer_t         *buf)
{
	ret_t ret;

	UNUSED(encoder);

	ret = cherokee_buffer_ensure_addlen (buf, 30);
	if (unlikely (ret != ret_ok)) {
		return ret;
	}

	return cherokee_buffer_add_str (buf, "Content-Encoding: br"CRLF);
}


ret_t
cherokee_encoder_brotli_init (cherokee_encoder_brotli_t *encoder,
                              cherokee_connection_t     *conn)
{
	UNUSED(conn);

	encoder->state = BrotliEncoderCreateInstance (NULL, NULL, NULL);
	if (unlikely (encoder->state == NULL)) {
		LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_BROTLI_INIT);
		return ret_error;
	}

	if (! BrotliEncoderSetParameter (encoder->state, BROTLI_PARAM_QUALITY,
	                                 (uint32_t) ENC_BROTLI_PROP(encoder)->quality) ||
	    ! BrotliEncoderSetParameter (encoder->state, BROTLI_PARAM_LGWIN,
	                                 (uint32_t) ENC_BROTLI_PROP(encoder)->lgwin))
	{
		LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_BROTLI_PARAM);
		BrotliEncoderDestroyInstance (encoder->state);
		encoder->state = NULL;
		return ret_error;
	}

	encoder->finished = false;
	return ret_ok;
}


static ret_t
do_encode (cherokee_encoder_brotli_t *encoder,
           cherokee_buffer_t         *in,
           cherokee_buffer_t         *out,
           BrotliEncoderOperation     op)
{
	size_t            avail_in;
	const uint8_t    *next_in;

	if (encoder->finished) {
		return (in->len > 0) ? ret_error : ret_ok;
	}

	if (unlikely (encoder->state == NULL)) {
		return ret_error;
	}

	avail_in     = in->len;
	next_in      = (const uint8_t *)in->buf;

	for (;;) {
		unsigned char buf[DEFAULT_READ_SIZE];
		size_t        avail_out = sizeof(buf);
		uint8_t      *next_out  = buf;
		size_t        produced;
		size_t        before_in = avail_in;
		ret_t         ret;

		if (! BrotliEncoderCompressStream (encoder->state, op,
		                                   &avail_in, &next_in,
		                                   &avail_out, &next_out, NULL))
		{
			LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_BROTLI_ENCODE);
			return ret_error;
		}

		produced = sizeof(buf) - avail_out;
		if (produced > 0) {
			ret = cherokee_buffer_add (out, (const char *)buf, produced);
			if (unlikely (ret != ret_ok)) {
				return ret;
			}
		}

		if (op == BROTLI_OPERATION_FINISH) {
			if (BrotliEncoderIsFinished (encoder->state)) {
				encoder->finished = true;
				return ret_ok;
			}
			if ((avail_in == before_in) && (produced == 0)) {
				LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_BROTLI_ENCODE);
				return ret_error;
			}
			continue;
		}

		if (op == BROTLI_OPERATION_FLUSH) {
			if ((avail_in == 0) &&
			    (! BrotliEncoderHasMoreOutput (encoder->state)))
			{
				return ret_ok;
			}
			if ((avail_in == before_in) && (produced == 0)) {
				LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_BROTLI_ENCODE);
				return ret_error;
			}
			continue;
		}

		/* BROTLI_OPERATION_PROCESS */
		if ((avail_in == 0) &&
		    (! BrotliEncoderHasMoreOutput (encoder->state)))
		{
			return ret_ok;
		}
		if ((avail_in == before_in) && (produced == 0)) {
			LOG_ERROR_S (CHEROKEE_ERROR_ENCODER_BROTLI_ENCODE);
			return ret_error;
		}
	}

}


ret_t
cherokee_encoder_brotli_encode (cherokee_encoder_brotli_t *encoder,
                                cherokee_buffer_t         *in,
                                cherokee_buffer_t         *out)
{
	return do_encode (encoder, in, out, BROTLI_OPERATION_PROCESS);
}

ret_t
cherokee_encoder_brotli_sync_flush (cherokee_encoder_brotli_t *encoder,
                                    cherokee_buffer_t         *in,
                                    cherokee_buffer_t         *out)
{
	return do_encode (encoder, in, out, BROTLI_OPERATION_FLUSH);
}

ret_t
cherokee_encoder_brotli_flush (cherokee_encoder_brotli_t *encoder,
                               cherokee_buffer_t         *in,
                               cherokee_buffer_t         *out)
{
	return do_encode (encoder, in, out, BROTLI_OPERATION_FINISH);
}
