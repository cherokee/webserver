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

#include <errno.h>
#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <unistd.h>

#define ENTRIES "streaming"

#define STREAMING_MAX_PACE_BPS      (1024ULL * 1024ULL * 1024ULL)  /* 1 GiB/s */
#define STREAMING_MAX_CAPACITY      (2ULL * 1024ULL * 1024ULL * 1024ULL) /* 2 GiB */
#define STREAMING_MAX_WAIT_MS       5000
#define STREAMING_BOOST0_BUCKET_MS  50ULL
#define STREAMING_BOOST0_BUCKET_MAX (16ULL * 1024ULL * 1024ULL)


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
parse_uint_cap (const char *str, cuint_t *value)
{
	uint64_t val = 0;

	if ((str == NULL) || (*str == '\0')) {
		return ret_error;
	}

	while (*str != '\0') {
		uint64_t d;

		if ((*str < '0') || (*str > '9')) {
			return ret_error;
		}

		d = (uint64_t)(*str - '0');
		if (val > (((uint64_t)INT_MAX) - d) / 10) {
			return ret_error;
		}
		val = val * 10 + d;
		str++;
	}

	*value = (cuint_t)val;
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
		n->rate_cap    = 0;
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

		} else if (equal_buf_str (&subconf->key, "rate_cap")) {
			ret = parse_uint_cap (subconf->val.buf, &props->rate_cap);
			if (ret != ret_ok) {
				LOG_ERROR (CHEROKEE_ERROR_HANDLER_STREAMING_RATE_CAP, subconf->val.buf);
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
	if (hdl->shaping) {
		TRACE (ENTRIES, "shaping summary: waits=%llu total_wait_ms=%llu\n",
		       (unsigned long long)hdl->wait_count,
		       (unsigned long long)hdl->wait_total_ms);
	}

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

	n->shaping        = false;
	n->tokens         = 0;
	n->capacity       = 0;
	n->bucket_max     = 0;
	n->pace_bps       = 0;
	n->last_refill_ms = 0;
	n->wait_count     = 0;
	n->wait_total_ms  = 0;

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


static cherokee_boolean_t
streaming_avg_bit_rate (cherokee_handler_streaming_t *hdl,
                        int64_t                       file_size,
                        double                       *avg_bps)
{
	cherokee_media_info_t *mi       = &hdl->media_info;
	double                 declared = 0.0;
	double                 computed = 0.0;

	if ((mi->bit_rate > 0) && isfinite ((double)mi->bit_rate)) {
		declared = (double)mi->bit_rate;
	}

	if ((mi->duration_us > 0) && (file_size > 0)) {
		long double bits = (long double)file_size * 8.0L * 1000000.0L;
		long double bps  = bits / (long double)mi->duration_us;

		if (bps > 0.0L) {
			if (bps > (long double)INT64_MAX) {
				bps = (long double)INT64_MAX;
			}
			computed = (double)bps;
		}
	}

	*avg_bps = (declared > computed) ? declared : computed;

	return ((*avg_bps > 0.0) && isfinite (*avg_bps));
}


static void
streaming_shaping_start (cherokee_handler_streaming_t *hdl)
{
	cherokee_connection_t              *conn  = HANDLER_CONN(hdl);
	cherokee_handler_file_t            *fhdl  = hdl->handler_file;
	cherokee_handler_streaming_props_t *props = HDL_STREAMING_PROP(hdl);
	cherokee_media_info_t              *mi    = &hdl->media_info;
	int64_t                             file_size;
	double                              avg_bps;
	double                              pace;
	double                              capacity;
	uint64_t                            quantum;

	hdl->shaping = false;

	if ((! props->rate) || (! mi->probed)) {
		return;
	}
	if (! http_method_with_body (conn->header.method)) {
		return;
	}

	file_size = (fhdl->info != NULL) ? (int64_t)fhdl->info->st_size : (int64_t)hdl->media_identity.size;
	if (file_size <= 0) {
		return;
	}

	if (! streaming_avg_bit_rate (hdl, file_size, &avg_bps)) {
		TRACE (ENTRIES, "shaping disabled: no usable bitrate or duration\n");
		return;
	}

	pace = (avg_bps / 8.0) * props->rate_factor;
	if ((! isfinite (pace)) || (pace < 1.0)) {
		pace = 1.0;
	}
	if (pace > (double)STREAMING_MAX_PACE_BPS) {
		pace = (double)STREAMING_MAX_PACE_BPS;
	}

	if (props->rate_cap > 0) {
		uint64_t cap_bytes = (uint64_t)props->rate_cap / 8;

		if (cap_bytes < 1) {
			cap_bytes = 1;
		}
		if ((uint64_t)pace > cap_bytes) {
			pace = (double)cap_bytes;
		}
	}

	hdl->pace_bps = (uint64_t)pace;
	if (hdl->pace_bps < 1) {
		hdl->pace_bps = 1;
	}

	capacity = props->rate_boost * (double)hdl->pace_bps;
	if ((! isfinite (capacity)) || (capacity < 0.0)) {
		capacity = 0.0;
	}
	if (capacity > (double)STREAMING_MAX_CAPACITY) {
		capacity = (double)STREAMING_MAX_CAPACITY;
	}
	hdl->capacity = (uint64_t)capacity;

	/* With rate_boost 0 the bucket holds no burst but still has to
	 * accumulate enough tokens to make progress, so use a quantum of
	 * about 50 ms of bandwidth as the bucket ceiling. This keeps the
	 * limiter wait (millisecond resolution) from throttling the
	 * effective rate far below the configured pace.
	 */
	if (hdl->capacity > 0) {
		hdl->bucket_max = hdl->capacity;
	} else {
		/* 50 ms of bandwidth, clamped to [1 byte, 16 MiB]. */
		quantum = (hdl->pace_bps * STREAMING_BOOST0_BUCKET_MS) / 1000ULL;
		if (quantum < 1) {
			quantum = 1;
		}
		if (quantum > STREAMING_BOOST0_BUCKET_MAX) {
			quantum = STREAMING_BOOST0_BUCKET_MAX;
		}
		hdl->bucket_max = quantum;
	}

	hdl->tokens         = hdl->capacity;
	hdl->last_refill_ms = cherokee_bogonow_msec;
	hdl->wait_count     = 0;
	hdl->wait_total_ms  = 0;
	hdl->shaping        = true;

	TRACE (ENTRIES, "shaping: avg=%llu bit/s pace=%llu B/s cap=%llu B burst=%.2fs tokens=%llu\n",
	       (unsigned long long)(avg_bps > 0.0 ? (uint64_t)avg_bps : 0),
	       (unsigned long long)hdl->pace_bps,
	       (unsigned long long)hdl->capacity,
	       props->rate_boost,
	       (unsigned long long)hdl->tokens);
}


static void
streaming_refill_tokens (cherokee_handler_streaming_t *hdl,
                         cherokee_msec_t               now)
{
	cherokee_msec_t elapsed;
	uint64_t        q;
	uint64_t        r;
	uint64_t        add;
	uint64_t        rem;

	elapsed = (now > hdl->last_refill_ms) ? (now - hdl->last_refill_ms) : 0;
	hdl->last_refill_ms = now;

	if ((elapsed == 0) || (hdl->tokens >= hdl->bucket_max)) {
		return;
	}

	q = (uint64_t)(elapsed / 1000);
	r = (uint64_t)(elapsed % 1000);

	if ((hdl->pace_bps > 0) && (q > UINT64_MAX / hdl->pace_bps)) {
		add = UINT64_MAX;
	} else {
		add = q * hdl->pace_bps;
		rem = (r * hdl->pace_bps) / 1000;
		if (add > (UINT64_MAX - rem)) {
			add = UINT64_MAX;
		} else {
			add += rem;
		}
	}

	if ((add >= hdl->bucket_max) || (hdl->tokens >= (hdl->bucket_max - add))) {
		hdl->tokens = hdl->bucket_max;
	} else {
		hdl->tokens += add;
	}
}


static cherokee_msec_t
streaming_wait_ms (uint64_t deficit,
                    uint64_t pace_bps)
{
	uint64_t num;
	uint64_t ms;

	if ((deficit == 0) || (pace_bps == 0)) {
		return 1;
	}

	if (deficit > (UINT64_MAX / 1000)) {
		num = UINT64_MAX;
	} else {
		num = deficit * 1000;
	}

	ms = num / pace_bps;
	if ((num % pace_bps) != 0) {
		ms++;
	}

	if (ms < 1) {
		ms = 1;
	}
	if (ms > STREAMING_MAX_WAIT_MS) {
		ms = STREAMING_MAX_WAIT_MS;
	}

	return (cherokee_msec_t)ms;
}


static ret_t
streaming_step_shaped (cherokee_handler_streaming_t *hdl,
                       cherokee_buffer_t            *buffer)
{
	cherokee_connection_t  *conn = HANDLER_CONN(hdl);
	cherokee_handler_file_t *fhdl = hdl->handler_file;
	off_t                   remaining;
	off_t                   want;
	uint64_t                target;
	cherokee_msec_t         now;
	ssize_t                 total;
	size_t                  to_read;

	if (unlikely (conn->header.method == http_options)) {
		return ret_eof;
	}

	remaining = conn->range_end - fhdl->offset + 1;
	if (remaining <= 0) {
		return ret_eof;
	}

	now = cherokee_bogonow_msec;
	streaming_refill_tokens (hdl, now);

	want = MIN ((off_t)DEFAULT_READ_SIZE, remaining);
	if (want <= 0) {
		return ret_eof;
	}

	target = (uint64_t)want;
	if (target > hdl->bucket_max) {
		target = hdl->bucket_max;
	}
	if (target == 0) {
		target = 1;
	}

	if (hdl->tokens < target) {
		uint64_t        deficit  = target - hdl->tokens;
		cherokee_msec_t wait_ms  = streaming_wait_ms (deficit, hdl->pace_bps);
		cherokee_msec_t until    = now + wait_ms;

		if (until > conn->limit_blocked_until) {
			conn->limit_blocked_until = until;
		}

		if (hdl->wait_count == 0) {
			TRACE (ENTRIES, "token wait: need=%llu tokens=%llu pace=%llu wait=%llums\n",
			       (unsigned long long)deficit,
			       (unsigned long long)hdl->tokens,
			       (unsigned long long)hdl->pace_bps,
			       (unsigned long long)wait_ms);
		}
		hdl->wait_count++;
		hdl->wait_total_ms += wait_ms;

		return ret_eagain;
	}

	to_read = (size_t)MIN ((uint64_t)want, hdl->tokens);
	if (to_read == 0) {
		return ret_eagain;
	}

	if (unlikely (cherokee_buffer_ensure_size (buffer, (size_t)(to_read + 1)) != ret_ok)) {
		return ret_error;
	}

	do {
		total = read (fhdl->fd, buffer->buf, to_read);
	} while ((total == -1) && (errno == EINTR));

	switch (total) {
	case 0:
		return ret_eof;
	case -1:
		return ret_error;
	default:
		buffer->len = (cuint_t)total;
		buffer->buf[buffer->len] = '\0';
		fhdl->offset += total;
		if ((uint64_t)total >= hdl->tokens) {
			hdl->tokens = 0;
		} else {
			hdl->tokens -= (uint64_t)total;
		}
	}

	if (fhdl->offset > conn->range_end) {
		return ret_eof_have_data;
	}

	return ret_ok;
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
#ifdef TRACE_ENABLED
	struct timeval                      probe_tv0;
	struct timeval                      probe_tv1;
#endif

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
#ifdef TRACE_ENABLED
		gettimeofday (&probe_tv0, NULL);
#endif
		if (streaming_probe_media (hdl) != ret_ok) {
			if (has_t) {
				return streaming_range_not_satisfiable (hdl, conn);
			}
			TRACE(ENTRIES, "Media could not be probed: %s\n", conn->request.buf);
		}
#ifdef TRACE_ENABLED
		gettimeofday (&probe_tv1, NULL);
		{
			long long dsec  = (long long)(probe_tv1.tv_sec - probe_tv0.tv_sec);
			long long dusec = (long long)(probe_tv1.tv_usec - probe_tv0.tv_usec);
			long long pms   = dsec * 1000 + dusec / 1000;
			if (pms < 0) pms = 0;

			TRACE(ENTRIES, "probe: %lldms format=%s probed=%d bitrate=%lld duration=%lldus\n",
			      pms, hdl->media_info.format, hdl->media_info.probed,
			      (long long)hdl->media_info.bit_rate,
			      (long long)hdl->media_info.duration_us);
		}
#endif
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

	/* Start pacing when enabled and media metadata is usable */
	streaming_shaping_start (hdl);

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
	if (hdl->shaping) {
		return streaming_step_shaped (hdl, buffer);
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
