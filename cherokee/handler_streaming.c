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
#include "handler_streaming.h"

#include "connection.h"
#include "connection-protected.h"
#include "util.h"

#include <limits.h>
#include <stdint.h>
#include <unistd.h>

#define ENTRIES "streaming"


PLUGIN_INFO_HANDLER_EASY_INIT (streaming, http_all_methods);


static ret_t
parse_decimal (const char *str, double *value)
{
	double             val        = 0.0;
	double             frac_scale = 0.1;
	cherokee_boolean_t seen_dot   = false;
	int                digits     = 0;

	if ((str == NULL) || (*str == '\0')) {
		return ret_error;
	}

	while (*str != '\0') {
		if ((*str >= '0') && (*str <= '9')) {
			if (++digits > 64) {
				return ret_error;
			}
			if (! seen_dot) {
				val = val * 10.0 + (double)(*str - '0');
			} else {
				val += (double)(*str - '0') * frac_scale;
				frac_scale *= 0.1;
			}
		} else if ((*str == '.') && (! seen_dot)) {
			seen_dot = true;
		} else {
			return ret_error;
		}
		str++;
	}

	if (digits == 0) {
		return ret_error;
	}

	*value = val;
	return ret_ok;
}


static ret_t
parse_time_seconds (const char *str, int64_t *time_us)
{
	const uint64_t     max_secs    = (uint64_t)(INT64_MAX / 1000000);
	uint64_t           secs        = 0;
	uint64_t           frac        = 0;
	uint64_t           total;
	int                frac_digits = 0;
	int                digits      = 0;
	cherokee_boolean_t seen_dot    = false;

	if ((str == NULL) || (*str == '\0')) {
		return ret_error;
	}

	while (*str != '\0') {
		if ((*str >= '0') && (*str <= '9')) {
			uint64_t d = (uint64_t)(*str - '0');

			digits++;
			if (! seen_dot) {
				if (secs > (max_secs - d) / 10) {
					return ret_deny;
				}
				secs = secs * 10 + d;
			} else if (frac_digits < 6) {
				frac = frac * 10 + d;
				frac_digits++;
			}
		} else if ((*str == '.') && (! seen_dot)) {
			seen_dot = true;
		} else {
			return ret_error;
		}
		str++;
	}

	if (digits == 0) {
		return ret_error;
	}

	while ((frac_digits > 0) && (frac_digits < 6)) {
		frac *= 10;
		frac_digits++;
	}

	total = secs * 1000000 + frac;
	if (total > (uint64_t)INT64_MAX) {
		return ret_deny;
	}

	*time_us = (int64_t)total;
	return ret_ok;
}


ret_t
cherokee_handler_streaming_props_free (cherokee_handler_streaming_props_t *props)
{
	if (props->props_file != NULL) {
		cherokee_handler_file_props_free (props->props_file);
		props->props_file = NULL;
	}

	return cherokee_handler_props_free_base (HANDLER_PROPS(props));
}


ret_t
cherokee_handler_streaming_configure (cherokee_config_node_t   *conf,
                                      cherokee_server_t        *srv,
                                      cherokee_module_props_t **_props)
{
	ret_t                               ret;
	cherokee_list_t                    *i;
	cherokee_handler_streaming_props_t *props;

	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, handler_streaming_props);

		cherokee_handler_props_init_base (HANDLER_PROPS(n),
		     MODULE_PROPS_FREE(cherokee_handler_streaming_props_free));

		n->rate        = true;
		n->rate_factor = 1.1;
		n->rate_boost  = 5.0;
		n->props_file  = NULL;

		*_props = MODULE_PROPS(n);
	}

	props = PROP_STREAMING(*_props);

	/* Parse 'streaming' parameters
	 */
	cherokee_config_node_foreach (i, conf) {
		cherokee_config_node_t *subconf = CONFIG_NODE(i);

		if (equal_buf_str (&subconf->key, "rate")) {
			ret = cherokee_atob (subconf->val.buf, &props->rate);
			if (ret != ret_ok) {
				LOG_ERROR (CHEROKEE_ERROR_HANDLER_STREAMING_RATE, subconf->val.buf);
				return ret_error;
			}

		} else if (equal_buf_str (&subconf->key, "rate_factor")) {
			ret = parse_decimal (subconf->val.buf, &props->rate_factor);
			if ((ret != ret_ok) ||
			    (props->rate_factor < 1.0) ||
			    (props->rate_factor > 10.0))
			{
				LOG_ERROR (CHEROKEE_ERROR_HANDLER_STREAMING_RATE_FACTOR, subconf->val.buf);
				return ret_error;
			}

		} else if (equal_buf_str (&subconf->key, "rate_boost")) {
			ret = parse_decimal (subconf->val.buf, &props->rate_boost);
			if ((ret != ret_ok) ||
			    (props->rate_boost < 0.0) ||
			    (props->rate_boost > 600.0))
			{
				LOG_ERROR (CHEROKEE_ERROR_HANDLER_STREAMING_RATE_BOOST, subconf->val.buf);
				return ret_error;
			}
		}
	}

	/* Parse 'file' parameters
	 */
	return cherokee_handler_file_configure (conf, srv, (cherokee_module_props_t **)&props->props_file);
}


ret_t
cherokee_handler_streaming_free (cherokee_handler_streaming_t *hdl)
{
	if (hdl->handler_file != NULL) {
		cherokee_handler_free ((void *) hdl->handler_file);
		hdl->handler_file = NULL;
	}

	return ret_ok;
}


ret_t
cherokee_handler_streaming_new (cherokee_handler_t      **hdl,
                                void                     *cnt,
                                cherokee_module_props_t  *props)
{
	ret_t ret;
	CHEROKEE_NEW_STRUCT (n, handler_streaming);

	/* Init the base class object
	 */
	cherokee_handler_init_base (HANDLER(n), cnt, HANDLER_PROPS(props), PLUGIN_INFO_HANDLER_PTR(streaming));

	MODULE(n)->free         = (module_func_free_t) cherokee_handler_streaming_free;
	MODULE(n)->init         = (handler_func_init_t) cherokee_handler_streaming_init;
	HANDLER(n)->step        = (handler_func_step_t) cherokee_handler_streaming_step;
	HANDLER(n)->add_headers = (handler_func_add_headers_t) cherokee_handler_streaming_add_headers;

	/* Init the instance fields before the sub-handler can fail
	 */
	n->handler_file           = NULL;
	memset (&n->media_identity, 0, sizeof (n->media_identity));
	memset (&n->media_info, 0, sizeof (n->media_info));
	n->media_info.duration_us = CHEROKEE_MEDIA_DURATION_UNKNOWN;
	n->media_identity_valid   = false;

	/* Instance the sub-handler
	 */
	ret = cherokee_handler_file_new ((cherokee_handler_t **)&n->handler_file, cnt,
	                                 MODULE_PROPS(PROP_STREAMING(props)->props_file));
	if (unlikely (ret != ret_ok)) {
		cherokee_handler_free (HANDLER(n));
		return ret;
	}

	/* Supported features: inherit the file sub-handler flags and
	 * never serve media encoded.
	 */
	HANDLER(n)->support = HANDLER(n->handler_file)->support | hsupport_no_encoding;

	/* Return the object
	 */
	*hdl = HANDLER(n);
	return ret_ok;
}


static ret_t
streaming_media_identity (cherokee_handler_streaming_t *hdl)
{
	cherokee_handler_file_t *fhdl = hdl->handler_file;

	if (hdl->media_identity_valid) {
		return ret_ok;
	}
	if ((fhdl == NULL) || (fhdl->fd < 0)) {
		return ret_error;
	}
	if (cherokee_media_identity_from_fd (fhdl->fd, &hdl->media_identity) != ret_ok) {
		return ret_error;
	}

	hdl->media_identity_valid = true;
	return ret_ok;
}


static ret_t
streaming_probe_media (cherokee_handler_streaming_t *hdl)
{
	cherokee_handler_file_t *fhdl = hdl->handler_file;

	if ((fhdl == NULL) || (fhdl->fd < 0)) {
		return ret_error;
	}
	if (streaming_media_identity (hdl) != ret_ok) {
		return ret_error;
	}
	if (cherokee_media_probe (fhdl->fd, &hdl->media_identity, &hdl->media_info) != ret_ok) {
		return ret_error;
	}
	if (! hdl->media_info.probed) {
		return ret_error;
	}

	return ret_ok;
}


static ret_t
streaming_seek_time (cherokee_handler_streaming_t *hdl,
                     int64_t                       time_us,
                     off_t                        *offset_out)
{
	cherokee_handler_file_t *fhdl = hdl->handler_file;
	uint64_t                 offset = 0;
	ret_t                    ret;

	if ((fhdl == NULL) || (fhdl->fd < 0) || (fhdl->info == NULL)) {
		return ret_error;
	}
	if (streaming_media_identity (hdl) != ret_ok) {
		return ret_error;
	}

	ret = cherokee_media_seek (fhdl->fd, &hdl->media_identity, time_us, &offset);
	if (ret != ret_ok) {
		return ret;
	}

	if ((fhdl->info->st_size <= 0) ||
	    (offset >= (uint64_t)fhdl->info->st_size) ||
	    ((uint64_t)(off_t)offset != offset))
	{
		return ret_error;
	}

	*offset_out = (off_t)offset;
	return ret_ok;
}


static ret_t
streaming_range_not_satisfiable (cherokee_handler_streaming_t *hdl,
                                 cherokee_connection_t        *conn)
{
	cherokee_handler_file_t *fhdl = hdl->handler_file;

	/* The error handler renders "Content-Range: bytes *" "/" size
	 * from conn->range_end.
	 */
	conn->range_start = 0;
	conn->range_end   = (fhdl->info != NULL) ? fhdl->info->st_size : 0;
	conn->error_code  = http_range_not_satisfiable;

	return ret_error;
}


ret_t
cherokee_handler_streaming_init (cherokee_handler_streaming_t *hdl)
{
	ret_t                               ret;
	cherokee_buffer_t                  *value = NULL;
	cherokee_boolean_t                  has_range;
	cherokee_boolean_t                  has_t          = false;
	cherokee_boolean_t                  t_out_of_range = false;
	int64_t                             time_us        = 0;
	cherokee_handler_file_t            *fhdl  = hdl->handler_file;
	cherokee_connection_t              *conn  = HANDLER_CONN(hdl);
	cherokee_handler_streaming_props_t *props = HDL_STREAMING_PROP(hdl);

	/* Parse the query arguments
	 */
	ret = cherokee_connection_parse_args (conn);
	if (unlikely (ret != ret_ok)) {
		conn->error_code = http_internal_error;
		return ret_error;
	}

	has_range = ((conn->range_start != -1) || (conn->range_end != -1));

	/* Time based seek: ?t=<seconds>. A valid Range header takes
	 * precedence and OPTIONS requests are never probed or seeked.
	 */
	if ((! has_range) &&
	    (conn->header.method != http_options) &&
	    (cherokee_avl_get_ptr (conn->arguments, "t", (void **)&value) == ret_ok))
	{
		if ((value == NULL) || (value->len == 0)) {
			conn->error_code = http_bad_request;
			return ret_error;
		}

		ret = parse_time_seconds (value->buf, &time_us);
		if (ret == ret_error) {
			conn->error_code = http_bad_request;
			return ret_error;
		}
		if (ret == ret_deny) {
			t_out_of_range = true;
		}
		has_t = true;
	}

	/* The file sub-handler must not share an iocache inode with a
	 * proxy/seeked fd offset; sendfile is only allowed when the
	 * request needs no probe nor seek.
	 */
	fhdl->bypass_iocache   = true;
	fhdl->disable_sendfile = (props->rate || has_t);

	/* Init the file sub-handler (stat, mime, conditionals, Range)
	 */
	ret = cherokee_handler_file_init (fhdl);
	if (unlikely (ret != ret_ok)) {
		return ret;
	}

	/* OPTIONS, matching conditional validators (304) and any other
	 * case without an open file are answered without probing.
	 */
	if ((conn->header.method == http_options) ||
	    (fhdl->not_modified) ||
	    (fhdl->fd < 0))
	{
		return ret_ok;
	}

	if (has_t && t_out_of_range) {
		return streaming_range_not_satisfiable (hdl, conn);
	}

	/* Probe when a time seek was requested or when pacing needs the
	 * media metadata. HEAD without ?t= never probes.
	 */
	if (has_t ||
	    (props->rate && http_method_with_body (conn->header.method)))
	{
		if (streaming_probe_media (hdl) != ret_ok) {
			if (has_t) {
				return streaming_range_not_satisfiable (hdl, conn);
			}
			TRACE(ENTRIES, "Media could not be probed: %s\n", conn->request.buf);
		}
	}

	if (has_t) {
		off_t offset;

		if ((hdl->media_info.duration_us >= 0) &&
		    (time_us >= hdl->media_info.duration_us))
		{
			return streaming_range_not_satisfiable (hdl, conn);
		}

		ret = streaming_seek_time (hdl, time_us, &offset);
		if (unlikely (ret != ret_ok)) {
			return streaming_range_not_satisfiable (hdl, conn);
		}

		conn->range_start = offset;
		conn->range_end   = fhdl->info->st_size - 1;
		conn->error_code  = http_partial_content;
		fhdl->offset      = offset;

		/* The probe uses pread() and never moves the fd offset. */
		if (lseek (fhdl->fd, offset, SEEK_SET) < 0) {
			conn->error_code = http_internal_error;
			return ret_error;
		}
	}

	return ret_ok;
}


ret_t
cherokee_handler_streaming_add_headers (cherokee_handler_streaming_t *hdl,
                                        cherokee_buffer_t            *buffer)
{
	ret_t ret;

	/* Add the real headers
	 */
	ret = cherokee_handler_file_add_headers (hdl->handler_file, buffer);

	/* The handler support flags might have changed. Re-sync while
	 * keeping the no-encoding flag.
	 */
	HANDLER(hdl)->support = HANDLER(hdl->handler_file)->support | hsupport_no_encoding;

	return ret;
}


ret_t
cherokee_handler_streaming_step (cherokee_handler_streaming_t *hdl,
                                 cherokee_buffer_t            *buffer)
{
	/* Call the real step
	 */
	return cherokee_handler_file_step (hdl->handler_file, buffer);
}


/* Library init function
 */
static cherokee_boolean_t _streaming_is_init = false;

void
PLUGIN_INIT_NAME(streaming) (cherokee_plugin_loader_t *loader)
{
	if (_streaming_is_init) return;
	_streaming_is_init = true;

	/* Load the dependences
	 */
	cherokee_plugin_loader_load (loader, "file");

	/* Initialize the media probe cache
	 */
	cherokee_media_cache_init ();
}
