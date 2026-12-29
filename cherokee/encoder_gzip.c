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

#include "encoder_gzip.h"
#include "plugin_loader.h"
#include "connection-protected.h"
#include "header.h"
#include "util.h"

#define ENTRIES "encoder,gzip"


/* Plug-in initialization
 */
PLUGIN_INFO_ENCODER_EASIEST_INIT (gzip);

/* Some operating systems for the gzip header */
enum {
	OS_UNIX = 3
};


static ret_t
props_free (cherokee_encoder_gzip_t *props)
{
	return cherokee_encoder_props_free_base (ENCODER_PROPS(props));
}

ret_t
cherokee_encoder_gzip_configure (cherokee_config_node_t   *config,
                                 cherokee_server_t        *srv,
                                 cherokee_module_props_t **_props)
{
	ret_t                          ret;
	cherokee_list_t               *i;
	cherokee_encoder_gzip_props_t *props;

	UNUSED(srv);

	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, encoder_gzip_props);

		cherokee_encoder_props_init_base (ENCODER_PROPS(n),
		                                  MODULE_PROPS_FREE(props_free));

		n->compression_level = Z_DEFAULT_COMPRESSION;
		n->disable_old_IE    = true;

		*_props = MODULE_PROPS(n);
	}

	props = PROP_GZIP(*_props);
	props->base.priority = CHEROKEE_ENCODER_PRIORITY_GZIP;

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

		} else if (equal_buf_str (&subconf->key, "disable_old_IE")) {
			ret = cherokee_atob (subconf->val.buf, &props->disable_old_IE);
			if (unlikely (ret != ret_ok)) {
				return ret_error;
			}
		}
	}

	return cherokee_encoder_configure (config, srv, _props);
}


ret_t
cherokee_encoder_gzip_new (cherokee_encoder_gzip_t  **encoder,
                           cherokee_encoder_props_t  *props)
{
	CHEROKEE_NEW_STRUCT (n, encoder_gzip);

	/* Init
	 */
	cherokee_encoder_init_base (ENCODER(n), PLUGIN_INFO_PTR(gzip), props);

	MODULE(n)->init         = (encoder_func_init_t) cherokee_encoder_gzip_init;
	MODULE(n)->free         = (module_func_free_t) cherokee_encoder_gzip_free;
	ENCODER(n)->add_headers = (encoder_func_add_headers_t) cherokee_encoder_gzip_add_headers;
	ENCODER(n)->encode      = (encoder_func_encode_t) cherokee_encoder_gzip_encode;
	ENCODER(n)->sync_flush  = (encoder_func_sync_flush_t) cherokee_encoder_gzip_sync_flush;
	ENCODER(n)->flush       = (encoder_func_flush_t) cherokee_encoder_gzip_flush;

	/* More stuff
	 */
	memset (&n->stream, 0, sizeof(z_stream));
	memset (&n->gzheader, 0, sizeof(gz_header));
	n->gzheader.os  = OS_UNIX;
	n->gzheader.time = 0;
	n->gzheader.done = 0;
	n->initialized  = false;
	n->ended        = false;

	/* Return the object
	 */
	*encoder = n;
	return ret_ok;
}


ret_t
cherokee_encoder_gzip_free (cherokee_encoder_gzip_t *encoder)
{
	if (encoder->initialized && (! encoder->ended)) {
		deflateEnd (&encoder->stream);
		encoder->ended = true;
	}

	free (encoder);
	return ret_ok;
}


ret_t
cherokee_encoder_gzip_add_headers (cherokee_encoder_gzip_t *encoder,
                                   cherokee_buffer_t       *buf)
{
	ret_t ret;

	UNUSED(encoder);

	ret = cherokee_buffer_ensure_addlen (buf, 50);
	if (unlikely (ret != ret_ok))
		return ret;

	return cherokee_buffer_add_str (buf, "Content-Encoding: gzip"CRLF);
}


static const char *
get_gzip_error_string (int err)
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

static cherokee_boolean_t
is_user_agent_IE_16 (cherokee_connection_t *conn)
{
	ret_t     ret;
	char     *m;
	char     *ref     = NULL;
	cuint_t   ref_len = 0;

	/* Get the User-Agent header
	 */
	ret = cherokee_header_get_known (&conn->header, header_user_agent, &ref, &ref_len);
	if ((ret != ret_ok) || (ref == NULL) || (ref_len <= 7)) {
		return false;
	}

	/* MSIE [1-6] */
	m = strncasestrn_s (ref, ref_len, "MSIE ");
	if (m == NULL) {
		return false;
	}

	if ((m[5] >= '1') && (m[5] <= '6')) {
		return true;
	}

	return false;
}


ret_t
cherokee_encoder_gzip_init (cherokee_encoder_gzip_t *encoder,
                            cherokee_connection_t   *conn)
{
	int       err;
	z_stream *z = &encoder->stream;

	/* Disable GZip for IE 1-6 clients
	 */
	if (likely (ENC_GZIP_PROP(encoder)->disable_old_IE)) {
		if (is_user_agent_IE_16 (conn)) {
			TRACE (ENTRIES, "Disabling encoder: %s\n", "MSIE [1-6] detected\n");
			return ret_deny;
		}
	}

	/* Use zlib's gzip wrapper.  The persistent gz_header must stay
	 * alive until deflateEnd() is called.
	 */
	err = deflateInit2 (z,
	                    ENC_GZIP_PROP(encoder)->compression_level,
	                    Z_DEFLATED,
	                    15 + 16,
	                    MAX_MEM_LEVEL,
	                    Z_DEFAULT_STRATEGY);
	if (err != Z_OK) {
		LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATEINIT2,
		           get_gzip_error_string(err));

		deflateEnd (z);
		encoder->ended = true;
		return ret_error;
	}

	err = deflateSetHeader (z, &encoder->gzheader);
	if (err != Z_OK) {
		LOG_ERROR (CHEROKEE_ERROR_ENCODER_HEADER,
		           get_gzip_error_string(err));

		deflateEnd (z);
		encoder->ended = true;
		return ret_error;
	}

	encoder->initialized = true;
	return ret_ok;
}


static ret_t
do_encode (cherokee_encoder_gzip_t *encoder,
           cherokee_buffer_t       *in,
           cherokee_buffer_t       *out,
           int                      flush)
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
				           get_gzip_error_string(err));
				return ret_error;
			}
			return ret_ok;
		}

		if (unlikely ((err != Z_OK) && (err != Z_BUF_ERROR))) {
			LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATE,
			           get_gzip_error_string(err), z->avail_in);

			deflateEnd (z);
			encoder->ended = true;
			return ret_error;
		}

		if (flush == Z_FINISH) {
			if ((err == Z_BUF_ERROR) && (produced == 0)) {
				LOG_ERROR (CHEROKEE_ERROR_ENCODER_DEFLATE,
				           get_gzip_error_string(err), z->avail_in);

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
cherokee_encoder_gzip_encode (cherokee_encoder_gzip_t *encoder,
                              cherokee_buffer_t       *in,
                              cherokee_buffer_t       *out)
{
	return do_encode (encoder, in, out, Z_NO_FLUSH);
}

ret_t
cherokee_encoder_gzip_sync_flush (cherokee_encoder_gzip_t *encoder,
                                  cherokee_buffer_t       *in,
                                  cherokee_buffer_t       *out)
{
	return do_encode (encoder, in, out, Z_SYNC_FLUSH);
}

ret_t
cherokee_encoder_gzip_flush (cherokee_encoder_gzip_t *encoder,
                             cherokee_buffer_t       *in,
                             cherokee_buffer_t       *out)
{
	return do_encode (encoder, in, out, Z_FINISH);
}
