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

#define ENTRIES    "streaming"
#define FLV_HEADER "FLV\x1\x1\0\0\0\x9\0\0\0\x9"


PLUGIN_INFO_HANDLER_EASY_INIT (streaming, http_all_methods);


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

		n->props_file       = NULL;
		n->auto_rate        = true;
		n->auto_rate_factor = 0.1;
		n->auto_rate_boost  = 5;

		*_props = MODULE_PROPS(n);
	}

	props = PROP_STREAMING(*_props);

	/* Parse 'streaming' parameters
	 */
	cherokee_config_node_foreach (i, conf) {
		cherokee_config_node_t *subconf = CONFIG_NODE(i);

		if (equal_buf_str (&subconf->key, "rate")) {
			ret = cherokee_atob (subconf->val.buf, &props->auto_rate);
			if (ret != ret_ok) return ret_error;

		} else if (equal_buf_str (&subconf->key, "rate_factor")) {
			props->auto_rate_factor = strtof (subconf->val.buf, NULL);

		} else if (equal_buf_str (&subconf->key, "rate_boost")) {
			ret = cherokee_atou (subconf->val.buf, &props->auto_rate_boost);
			if (ret != ret_ok) return ret_error;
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
	}

	cherokee_buffer_mrproper (&hdl->local_file);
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

	/* Instance the sub-handler
	 */
	ret = cherokee_handler_file_new ((cherokee_handler_t **)&n->handler_file, cnt,
	                                 MODULE_PROPS(PROP_STREAMING(props)->props_file));
	if (ret != ret_ok) {
		return ret_ok;
	}

	/* Supported features
	*/
	HANDLER(n)->support = HANDLER(n->handler_file)->support;

	/* Init props
	 */
	cherokee_buffer_init (&n->local_file);

	memset (&n->media_identity, 0, sizeof (n->media_identity));
	memset (&n->media_info, 0, sizeof (n->media_info));
	n->media_info.duration_us = CHEROKEE_MEDIA_DURATION_UNKNOWN;
	n->media_identity_valid   = false;
	n->start                  = -1;
	n->start_flv              = false;
	n->start_time             = -1;
	n->auto_rate_bps          = -1;
	n->boost_until            = 0;

	/* Return the object
	 */
	*hdl = HANDLER(n);
	return ret_ok;
}

static ret_t
parse_time_start (cherokee_handler_streaming_t *hdl,
                  cherokee_buffer_t            *value)
{
	float                  start;
	char                  *end    = NULL;
	cherokee_connection_t *conn   = HANDLER_CONN(hdl);

	start = strtof (value->buf, &end);
	if (*end != '\0') {
		goto error;
	}

	if (start < 0) {
		goto error;
	}

	TRACE(ENTRIES, "Starting time: %f\n", start);
	hdl->start_time = start;
	return ret_ok;

error:
	conn->error_code = http_range_not_satisfiable;
	return ret_error;
}


static ret_t
parse_offset_start (cherokee_handler_streaming_t *hdl,
                    cherokee_buffer_t            *value)
{
	long                   start;
	char                  *end    = NULL;
	cherokee_connection_t *conn   = HANDLER_CONN(hdl);

	start = strtol (value->buf, &end, 10);
	if (*end != '\0') {
		goto error;
	}

	if (start < 0) {
		goto error;
	}

	if (start > hdl->handler_file->info->st_size) {
		goto error;
	}

	TRACE(ENTRIES, "Starting point: %d\n", start);
	hdl->start = start;
	return ret_ok;

error:
	conn->error_code = http_range_not_satisfiable;
	return ret_error;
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
                     int64_t                      time_us,
                     off_t                       *offset_out)
{
	cherokee_handler_file_t *fhdl = hdl->handler_file;
	uint64_t                 offset;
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
set_rate (cherokee_handler_streaming_t *hdl,
          cherokee_connection_t        *conn,
          long                          rate)
{
	cherokee_handler_streaming_props_t *props = HDL_STREAMING_PROP(hdl);

	if (rate <= 0)
		return ret_ok;

	/* This will be the real limit
	 */
	hdl->auto_rate_bps = rate + (rate * props->auto_rate_factor);

	/* Special 'initial boosting' limit
	 */
	conn->limit_bps = props->auto_rate_boost * hdl->auto_rate_bps;
	conn->limit_rate = true;

	/* How long the initial boost last..
	 */
	if (hdl->start > 0) {
		hdl->boost_until = hdl->start + conn->limit_bps;
	} else {
		hdl->boost_until = conn->limit_bps;
	}

	TRACE(ENTRIES, "Limiting rate (initial boost): %d bytes, until=%d\n",
	      conn->limit_bps, hdl->boost_until);
	return ret_ok;
}


static ret_t
set_auto_rate (cherokee_handler_streaming_t *hdl)
{
	int64_t                  rate;
	int64_t                  secs;
	cherokee_handler_file_t *fhdl = hdl->handler_file;
	cherokee_connection_t   *conn = HANDLER_CONN(hdl);

	if (streaming_probe_media (hdl) != ret_ok) {
		return ret_error;
	}

	/* bits/s to bytes/s
	 */
	rate = (hdl->media_info.bit_rate > 0) ? (hdl->media_info.bit_rate / 8) : 0;
	secs = (hdl->media_info.duration_us > 0) ? (hdl->media_info.duration_us / 1000000) : 0;

	TRACE(ENTRIES, "Duration: %lld seconds\n", (long long)secs);
	TRACE(ENTRIES, "Rate: %lld bps (%lld bytes/s)\n",
	      (long long)hdl->media_info.bit_rate, (long long)rate);

	if (likely (secs > 0) && (fhdl->info != NULL)) {
		int64_t tmp = (int64_t)(fhdl->info->st_size / secs);

		if (tmp > rate) {
			rate = tmp;
			TRACE(ENTRIES, "New rate: %lld bytes/s\n", (long long)rate);
		}
	}

	if (rate <= 0) {
		return ret_ok;
	}
	if (rate > INT_MAX) {
		rate = INT_MAX;
	}

	return set_rate (hdl, conn, (long)rate);
}


ret_t
cherokee_handler_streaming_init (cherokee_handler_streaming_t *hdl)
{
	ret_t                               ret;
	cherokee_buffer_t                  *value;
	cherokee_boolean_t                  is_flv = false;
	cherokee_boolean_t                  is_mp3 = false;
	cherokee_buffer_t                  *mime   = NULL;
	cherokee_connection_t              *conn   = HANDLER_CONN(hdl);
	cherokee_handler_streaming_props_t *props  = HDL_STREAMING_PROP(hdl);

	/* Local File
	 */
	cherokee_buffer_add_buffer (&hdl->local_file, &conn->local_directory);
	cherokee_buffer_add_buffer (&hdl->local_file, &conn->request);

	/* Init sub-handler
	 */
	ret = cherokee_handler_file_init (hdl->handler_file);
	if (unlikely (ret != ret_ok))
		return ret;

	/* Media type detection
	 */
	if (hdl->handler_file->mime) {
		cherokee_mime_entry_get_type (hdl->handler_file->mime, &mime);
	}

	if (mime != NULL) {
		if (cherokee_buffer_cmp_str (mime, "video/x-flv") == 0) {
			is_flv = true;
		} else if (cherokee_buffer_cmp_str (mime, "audio/mpeg") == 0) {
			is_mp3 = true;
		}
	}

	/* Parse arguments
	 */
	ret = cherokee_connection_parse_args (conn);
	if (ret == ret_ok) {
		ret = cherokee_avl_get_ptr (conn->arguments, "start", (void **) &value);
		if ((ret == ret_ok) && (value != NULL) && (value->len > 0)) {
			/* Set the starting point
			 */
			if (is_flv) {
				ret = parse_offset_start (hdl, value);
				if (ret != ret_ok)
					return ret_error;

			} else if (is_mp3) {
				ret = parse_time_start (hdl, value);
				if (ret != ret_ok)
					return ret_error;
			}
		}
	}

	/* Seeking
	 */
	if ((is_flv) && (hdl->start > 0)) {
		ret = cherokee_handler_file_seek (hdl->handler_file, hdl->start);
		if (unlikely (ret != ret_ok)) {
			return ret_error;
		}
		hdl->start_flv = true;

	} else if ((is_mp3) && (hdl->start_time > 0)) {
		off_t   offset;
		int64_t time_us;

		if (! (hdl->start_time >= 0) ||
		    (hdl->start_time > (float)(INT64_MAX / 1000000)))
		{
			return ret_error;
		}

		ret = streaming_probe_media (hdl);
		if (ret != ret_ok) {
			return ret_error;
		}

		time_us = (int64_t)(hdl->start_time * 1000000.0);
		ret = streaming_seek_time (hdl, time_us, &offset);
		if (unlikely (ret != ret_ok)) {
			goto out;
		}

		ret = cherokee_handler_file_seek (hdl->handler_file, offset);
		if (unlikely (ret != ret_ok)) {
			return ret_error;
		}
		if (lseek (hdl->handler_file->fd, offset, SEEK_SET) < 0) {
			return ret_error;
		}
		hdl->start = offset;
	}

	/* Set the Bitrate limit
	 */
	if (props->auto_rate) {
		set_auto_rate (hdl);
	}

out:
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

	/* The handler support flags might have changed. Re-sync.
	 */
	HANDLER(hdl)->support = HANDLER(hdl->handler_file)->support;

	return ret;
}

ret_t
cherokee_handler_streaming_step (cherokee_handler_streaming_t *hdl,
                                 cherokee_buffer_t            *buffer)
{
	cherokee_connection_t *conn = HANDLER_CONN(hdl);

	/* FLV's "start" parameter
	 */
	if (hdl->start_flv) {
		cherokee_buffer_add_str (buffer, FLV_HEADER);
		hdl->start_flv = false;
		return ret_ok;
	}

	/* Check the initial boost
	 */
	if ((conn->limit_bps > hdl->auto_rate_bps) &&
	    (hdl->handler_file->offset > hdl->boost_until))
	{
		conn->limit_bps  = hdl->auto_rate_bps;
		conn->limit_rate = true;

		TRACE(ENTRIES, "Limiting rate: %d bytes/s\n", conn->limit_bps);
	}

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
