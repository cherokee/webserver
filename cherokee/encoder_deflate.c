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
#include "encoder_deflate.h"
#include "plugin_loader.h"
#include "util.h"


/* Plug-in initialization
 */
PLUGIN_INFO_ENCODER_EASIEST_INIT (deflate);


static ret_t
props_free (cherokee_encoder_deflate_t *props)
{
	return cherokee_encoder_props_free_base (ENCODER_PROPS(props));
}

ret_t
cherokee_encoder_deflate_configure (cherokee_config_node_t   *config,
                                    cherokee_server_t        *srv,
                                    cherokee_module_props_t **_props)
{
	ret_t                             ret;
	cherokee_list_t                  *i;
	cherokee_encoder_deflate_props_t *props;

	UNUSED(srv);

	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, encoder_deflate_props);

		cherokee_encoder_props_init_base (ENCODER_PROPS(n),
		                                  MODULE_PROPS_FREE(props_free));

		n->compression_level = 4;
		*_props = MODULE_PROPS(n);
	}

	props = PROP_DEFLATE(*_props);
	props->base.priority = CHEROKEE_ENCODER_PRIORITY_DEFLATE;

	cherokee_config_node_foreach (i, config) {
		cherokee_config_node_t *subconf = CONFIG_NODE(i);

		if (equal_buf_str (&subconf->key, "compression_level")) {
			if (subconf->val.len == 0) {
				continue;
			}
			ret = cherokee_atoi (subconf->val.buf, &props->compression_level);
			if (unlikely ((ret != ret_ok) ||
			              (props->compression_level < 0) ||
			              (props->compression_level > 9)))
			{
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_BAD_LEVEL,
				           subconf->val.buf ? subconf->val.buf : "");
				return ret_error;
			}
		}
	}

	return cherokee_encoder_configure (config, srv, _props);
}


ret_t
cherokee_encoder_deflate_new (cherokee_encoder_deflate_t **encoder,
                              cherokee_encoder_props_t    *props)
{
	CHEROKEE_NEW_STRUCT (n, encoder_deflate);

	/* Init
	 */
	cherokee_encoder_init_base (ENCODER(n), PLUGIN_INFO_PTR(deflate), props);

	MODULE(n)->init         = (encoder_func_init_t) cherokee_encoder_deflate_init;
	MODULE(n)->free         = (module_func_free_t) cherokee_encoder_deflate_free;
	ENCODER(n)->add_headers = (encoder_func_add_headers_t) cherokee_encoder_deflate_add_headers;
	ENCODER(n)->encode      = (encoder_func_encode_t) cherokee_encoder_deflate_encode;
	ENCODER(n)->sync_flush  = (encoder_func_sync_flush_t) cherokee_encoder_deflate_sync_flush;
	ENCODER(n)->flush       = (encoder_func_flush_t) cherokee_encoder_deflate_flush;

	/* More stuff
	 */
	memset (&n->stream, 0, sizeof(z_stream));
	n->initialized = false;
	n->ended       = false;

	/* Return the object
	 */
	*encoder = n;
	return ret_ok;
}


ret_t
cherokee_encoder_deflate_free (cherokee_encoder_deflate_t *encoder)
{
	if (encoder->initialized && (! encoder->ended)) {
		deflateEnd (&encoder->stream);
		encoder->ended = true;
	}

	free (encoder);
	return ret_ok;
}


ret_t
cherokee_encoder_deflate_add_headers (cherokee_encoder_deflate_t *encoder,
                                      cherokee_buffer_t          *buf)
{
	ret_t ret;

	UNUSED(encoder);

	ret = cherokee_buffer_ensure_addlen (buf, 50);
	if (unlikely (ret != ret_ok))
		return ret;

	return cherokee_buffer_add_str (buf, "Content-Encoding: deflate"CRLF);
}


static const char *
get_deflate_error_string (int err)
{
	switch (err) {
	case Z_NEED_DICT:     return "Need dict.";
	case Z_ERRNO:         return "Errno";
	case Z_STREAM_ERROR:  return "Stream error";
	case Z_DATA_ERROR:    return "Data error";
	case Z_MEM_ERROR:     return "Memory error";
	case Z_BUF_ERROR:     return "Buffer error";
	case Z_VERSION_ERROR: return "Version error";
	default:
		SHOULDNT_HAPPEN;
	}

	return "unknown";
}


ret_t
cherokee_encoder_deflate_init (cherokee_encoder_deflate_t *encoder,
                               cherokee_connection_t      *conn)
{
	int       err;
	z_stream *z = &encoder->stream;

	UNUSED (conn);

	/* Raw DEFLATE (-MAX_WBITS) keeps existing Content-Encoding:
	 * deflate wire compatibility; switching to the zlib wrapper is a
	 * separate compatibility decision.
	 */
	err = deflateInit2 (z,
	                    ENC_DEFLATE_PROP(encoder)->compression_level,
	                    Z_DEFLATED,
	                    -MAX_WBITS,
	                    MAX_MEM_LEVEL,
	                    Z_DEFAULT_STRATEGY);
	if (err != Z_OK) {
		LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATEINIT2,
		           get_deflate_error_string(err));

		deflateEnd (z);
		encoder->ended = true;
		return ret_error;
	}

	encoder->initialized = true;
	return ret_ok;
}


static ret_t
do_encode (cherokee_encoder_deflate_t *encoder,
           cherokee_buffer_t          *in,
           cherokee_buffer_t          *out,
           int                         flush)
{
	int       err;
	uInt      produced;
	ret_t     ret;
	z_stream *z    = &encoder->stream;

	if (encoder->ended) {
		return (in->len > 0) ? ret_error : ret_ok;
	}

	if ((size_t)in->len > (size_t)UINT_MAX) {
		return ret_error;
	}

	z->next_in  = (Byte *)in->buf;
	z->avail_in = (uInt)in->len;

	for (;;) {
		cchar_t buf[DEFAULT_READ_SIZE];

		z->next_out  = (Byte *)buf;
		z->avail_out = sizeof(buf);

		err = deflate (z, flush);
		produced = sizeof(buf) - z->avail_out;

		if (produced > 0) {
			ret = cherokee_buffer_add (out, buf, produced);
			if (unlikely (ret != ret_ok)) {
				deflateEnd (z);
				encoder->ended = true;
				return ret;
			}
		}

		if (err == Z_STREAM_END) {
			err = deflateEnd (z);
			encoder->ended = true;
			if (err != Z_OK) {
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATEEND,
				           get_deflate_error_string(err));
				return ret_error;
			}
			return ret_ok;
		}

		if (unlikely ((err != Z_OK) && (err != Z_BUF_ERROR))) {
			LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATE,
			           get_deflate_error_string(err), z->avail_in);

			deflateEnd (z);
			encoder->ended = true;
			return ret_error;
		}

		if (flush == Z_FINISH) {
			if ((err == Z_BUF_ERROR) && (produced == 0)) {
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATE,
				           get_deflate_error_string(err), z->avail_in);

				deflateEnd (z);
				encoder->ended = true;
				return ret_error;
			}
			continue;
		}

		if ((err == Z_BUF_ERROR) && (produced == 0)) {
			return ret_ok;
		}

		if ((z->avail_out != 0) && (z->avail_in == 0)) {
			return ret_ok;
		}
	}
}


ret_t
cherokee_encoder_deflate_encode (cherokee_encoder_deflate_t *encoder,
                                 cherokee_buffer_t          *in,
                                 cherokee_buffer_t          *out)
{
	return do_encode (encoder, in, out, Z_NO_FLUSH);
}


ret_t
cherokee_encoder_deflate_sync_flush (cherokee_encoder_deflate_t *encoder,
                                     cherokee_buffer_t          *in,
                                     cherokee_buffer_t          *out)
{
	return do_encode (encoder, in, out, Z_SYNC_FLUSH);
}


ret_t
cherokee_encoder_deflate_flush (cherokee_encoder_deflate_t *encoder,
                                cherokee_buffer_t          *in,
                                cherokee_buffer_t          *out)
{
	return do_encode (encoder, in, out, Z_FINISH);
}
