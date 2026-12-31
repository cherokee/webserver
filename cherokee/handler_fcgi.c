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

#include <fcntl.h>

#include "handler_fcgi.h"
#include "header.h"
#include "connection-protected.h"
#include "util.h"
#include "thread.h"
#include "source_interpreter.h"
#include "bogotime.h"
#include "error_log.h"

#include "fastcgi.h"

#define FCGI_REQUEST_ID      1
#define FCGI_STDERR_LOG_MAX  512
#define ENTRIES              "fcgi,handler"


#define set_env(cgi,key,val,len) \
	set_env_pair (cgi, key, sizeof(key)-1, val, len)


static void set_env_pair (cherokee_handler_cgi_base_t *cgi_base,
                          const char *key, int key_len,
                          const char *val, int val_len);

/* Plug-in initialization
 */
CGI_LIB_INIT (fcgi, http_all_methods);


static ret_t
fcgi_protocol_error (cherokee_handler_fcgi_t *hdl)
{
	cherokee_handler_cgi_base_t *cgi  = HDL_CGI_BASE(hdl);
	cherokee_connection_t       *conn = HANDLER_CONN(hdl);

	cgi->got_error = true;
	cgi->got_eof   = true;
	if (conn->error_code == http_ok)
		conn->error_code = http_bad_gateway;

	return ret_error;
}


static ret_t
fcgi_deactivate_to_polling (cherokee_handler_fcgi_t *hdl, int fallback)
{
	int mode = hdl->socket.blocking;

	hdl->socket.blocking = socket_closed;
	if ((mode != FDPOLL_MODE_READ) && (mode != FDPOLL_MODE_WRITE))
		mode = fallback;

	return cherokee_thread_deactive_to_polling (HANDLER_THREAD(hdl),
	                                            HANDLER_CONN(hdl),
	                                            hdl->socket.socket,
	                                            mode, false);
}


static void
log_stderr_record (cuint_t len, const char *data)
{
	char    buf[FCGI_STDERR_LOG_MAX + 1];
	cuint_t i;
	cuint_t n;

	if ((len == 0) || (data == NULL))
		return;

	n = MIN (len, FCGI_STDERR_LOG_MAX);
	for (i = 0; i < n; i++) {
		unsigned char c = (unsigned char)data[i];

		if ((c == '\n') || (c == '\r') || (c == '\t'))
			buf[i] = ' ';
		else if ((c < 0x20) || (c >= 0x7f))
			buf[i] = '.';
		else
			buf[i] = (char)c;
	}
	buf[n] = '\0';

	LOG_ERROR (CHEROKEE_ERROR_HANDLER_FCGI_STDERR, buf);
}


/* Methods implementation
 */
static ret_t
process_package (cherokee_handler_fcgi_t *hdl, cherokee_buffer_t *inbuf, cherokee_buffer_t *outbuf)
{
	FCGI_Header                 *header;
	cuint_t                      len;
	char                        *data;
	cuint_t                      type;
	cuint_t                      id;
	cuint_t                      padding;
	cuint_t                      needed;
	cherokee_handler_cgi_base_t *cgi = HDL_CGI_BASE(hdl);

	/* Is there enough information?
	 */
	if (inbuf->len < sizeof(FCGI_Header))
		return ret_ok;

	/* At least there is a header
	 */
	header = (FCGI_Header *)inbuf->buf;

	if (header->version != FCGI_VERSION_1) {
		TRACE (ENTRIES, "bad record version %d\n", header->version);
		LOG_ERROR_S (CHEROKEE_ERROR_HANDLER_FCGI_VERSION);
		return fcgi_protocol_error (hdl);
	}

	/* Read the header
	 */
	type    =  header->type;
	padding =  header->paddingLength;
	id      = (header->requestIdB0     | (header->requestIdB1 << 8));
	len     = (header->contentLengthB0 | (header->contentLengthB1 << 8));
	data    = inbuf->buf +  FCGI_HEADER_LEN;
	needed  = FCGI_HEADER_LEN + len + padding;

	TRACE (ENTRIES, "have %d, hdr=%d exp_len=%d pad=%d\n", inbuf->len, FCGI_HEADER_LEN, len, padding);

	/* Management and unknown record types are consumed and ignored so
	 * they are never mixed into the response body.  Stream types that
	 * only flow in the other direction are protocol errors.
	 */
	if ((type != FCGI_STDERR) &&
	    (type != FCGI_STDOUT) &&
	    (type != FCGI_END_REQUEST)) {
		if ((type != FCGI_GET_VALUES) &&
		    (type != FCGI_GET_VALUES_RESULT) &&
		    (type != FCGI_UNKNOWN_TYPE) &&
		    (type <= FCGI_MAXTYPE)) {
			TRACE (ENTRIES, "bad record type %d\n", type);
			LOG_ERROR_S (CHEROKEE_ERROR_HANDLER_FCGI_PARSING);
			return fcgi_protocol_error (hdl);
		}
		if (needed > inbuf->len) {
			TRACE (ENTRIES, "Incomplete: %d < %d\n", needed, inbuf->len);
			return ret_ok;
		}
		TRACE (ENTRIES, "ignoring record type %d\n", type);
		cherokee_buffer_move_to_begin (inbuf, needed);
		return ret_eagain;
	}

	if (id != FCGI_REQUEST_ID) {
		TRACE (ENTRIES, "unexpected request id %d\n", id);
		LOG_ERROR_S (CHEROKEE_ERROR_HANDLER_FCGI_PARSING);
		return fcgi_protocol_error (hdl);
	}

	if ((type == FCGI_END_REQUEST) && (len != sizeof(FCGI_EndRequestBody))) {
		TRACE (ENTRIES, "invalid END_REQUEST length %d\n", len);
		LOG_ERROR_S (CHEROKEE_ERROR_HANDLER_FCGI_PARSING);
		return fcgi_protocol_error (hdl);
	}

	/* Is the package complete?
	 */
	if (needed > inbuf->len) {
		TRACE (ENTRIES, "Incomplete: %d < %d\n", needed, inbuf->len);
		return ret_ok;
	}

	/* It has received the full package content
	 */
	switch (type) {
	case FCGI_STDERR:
		TRACE (ENTRIES, "READ:STDERR (%d)", len);

		log_stderr_record (len, data);

		/* Debug mode */
		if ((hdl->src_ref != NULL) &&
		    (hdl->src_ref->type == source_interpreter) &&
		    (SOURCE_INT(hdl->src_ref)->debug)) {
			PRINT_MSG ("%.*s\n", (int)len, data);
		}

		break;

	case FCGI_STDOUT:
		TRACE (ENTRIES, "READ:STDOUT eof=%d: %d", cgi->got_eof, len);
		if (unlikely (cherokee_buffer_add (outbuf, data, len) != ret_ok))
			return ret_nomem;
		break;

	case FCGI_END_REQUEST: {
		FCGI_EndRequestBody *body = (FCGI_EndRequestBody *)data;
		cuint_t              app_status;
		cuint_t              protocol_status;

		app_status = ((cuint_t)body->appStatusB3 << 24) |
		             ((cuint_t)body->appStatusB2 << 16) |
		             ((cuint_t)body->appStatusB1 <<  8) |
		             ((cuint_t)body->appStatusB0);
		protocol_status = body->protocolStatus;

		TRACE (ENTRIES, "READ:END app=%d protocol=%d", app_status, protocol_status);

		if (protocol_status != FCGI_REQUEST_COMPLETE) {
			LOG_ERROR (CHEROKEE_ERROR_HANDLER_FCGI_END_STATUS,
			           app_status, protocol_status);
			return fcgi_protocol_error (hdl);
		}

		if (app_status != 0) {
			LOG_WARNING (CHEROKEE_ERROR_HANDLER_FCGI_END_STATUS,
			             app_status, protocol_status);
		}

		cgi->got_end_request = true;
		cgi->got_eof         = true;
		break;
	}

	default:
		SHOULDNT_HAPPEN;
	}

	cherokee_buffer_move_to_begin (inbuf, needed);
	TRACE (ENTRIES, "- FCGI left %d\n", inbuf->len);

	if (cgi->got_end_request) {
		/* Ignore anything the backend sent after END_REQUEST. */
		cherokee_buffer_clean (inbuf);
	}

	return ret_eagain;
}


static ret_t
process_buffer (cherokee_handler_fcgi_t *hdl, cherokee_buffer_t *inbuf, cherokee_buffer_t *outbuf)
{
	ret_t                        ret;
	cherokee_handler_cgi_base_t *cgi = HDL_CGI_BASE(hdl);

	do {
		ret = process_package (hdl, inbuf, outbuf);
	} while ((ret == ret_eagain) && (! cgi->got_end_request));

	if ((ret == ret_error) || (ret < ret_ok))
		return ret;

	if (cgi->got_end_request) {
		return cherokee_buffer_is_empty (outbuf) ? ret_eof : ret_ok;
	}

	if (ret == ret_ok) {
		if (cherokee_buffer_is_empty (outbuf))
			return (cgi->got_eof) ? ret_eof : ret_eagain;
	}

	return ret;
}


static ret_t
read_from_fcgi (cherokee_handler_cgi_base_t *cgi, cherokee_buffer_t *buffer)
{
	ret_t                    ret;
	ret_t                    poll_ret;
	size_t                   read = 0;
	cherokee_handler_fcgi_t *fcgi = HDL_FCGI(cgi);
	cherokee_connection_t   *conn = HANDLER_CONN(cgi);

	if (cgi->got_error)
		return ret_error;

	if (cgi->got_eof)
		return cherokee_buffer_is_empty (buffer) ? ret_eof : ret_eof_have_data;

	ret = cherokee_socket_bufread (&fcgi->socket, &fcgi->write_buffer, DEFAULT_READ_SIZE, &read);

	switch (ret) {
	case ret_eagain:
		poll_ret = fcgi_deactivate_to_polling (fcgi, FDPOLL_MODE_READ);
		if (unlikely (poll_ret != ret_ok)) {
			cgi->got_eof   = true;
			cgi->got_error = true;
			if (conn->error_code == http_ok)
				conn->error_code = http_bad_gateway;
			return ret_error;
		}
		return ret_eagain;

	case ret_ok:
		ret = process_buffer (fcgi, &fcgi->write_buffer, buffer);
		TRACE (ENTRIES, "%d bytes read, buffer.len %d\n", read, buffer->len);

		if (ret == ret_error) {
			cgi->got_eof   = true;
			cgi->got_error = true;
			if (conn->error_code == http_ok)
				conn->error_code = http_bad_gateway;
			return ret_error;
		}
		if (ret < ret_ok) {
			cgi->got_eof   = true;
			cgi->got_error = true;
			return ret;
		}

		if (cgi->got_eof)
			return cherokee_buffer_is_empty (buffer) ? ret_eof : ret_eof_have_data;

		if ((ret == ret_eagain) && cherokee_buffer_is_empty (buffer)) {
			poll_ret = fcgi_deactivate_to_polling (fcgi, FDPOLL_MODE_READ);
			if (unlikely (poll_ret != ret_ok)) {
				cgi->got_eof   = true;
				cgi->got_error = true;
				if (conn->error_code == http_ok)
					conn->error_code = http_bad_gateway;
				return ret_error;
			}
		}
		return ret;

	case ret_eof:
	case ret_error:
		if (! cgi->got_end_request) {
			TRACE (ENTRIES, "%s \n", "Premature backend EOF");
			LOG_ERROR_S (CHEROKEE_ERROR_HANDLER_FCGI_EOF);
		}
		cgi->got_eof   = true;
		cgi->got_error = true;
		if (conn->error_code == http_ok)
			conn->error_code = http_bad_gateway;
		return ret_error;

	default:
		RET_UNKNOWN(ret);
	}

	SHOULDNT_HAPPEN;
	return ret_error;
}


static ret_t
props_free (cherokee_handler_fcgi_props_t *props)
{
	if (props->balancer != NULL)
		cherokee_balancer_free (props->balancer);

	return cherokee_handler_cgi_base_props_free (PROP_CGI_BASE(props));
}


ret_t
cherokee_handler_fcgi_configure (cherokee_config_node_t   *conf,
                                 cherokee_server_t        *srv,
                                 cherokee_module_props_t **_props)
{
	ret_t                          ret;
	cherokee_list_t               *i;
	cherokee_handler_fcgi_props_t *props;

	/* Instance a new property object
	 */
	if (*_props == NULL) {
		CHEROKEE_NEW_STRUCT (n, handler_fcgi_props);

		cherokee_handler_cgi_base_props_init_base (PROP_CGI_BASE(n),
		                                           MODULE_PROPS_FREE(props_free));

		n->balancer = NULL;

		*_props = MODULE_PROPS(n);
	}

	props = PROP_FCGI(*_props);

	/* Init base class
	 */
	ret = cherokee_handler_cgi_base_configure (conf, srv, _props);
	if (ret != ret_ok) return ret;

	/* Parse the configuration tree
	 */
	cherokee_config_node_foreach (i, conf) {
		cherokee_config_node_t *subconf = CONFIG_NODE(i);

		if (equal_buf_str (&subconf->key, "balancer")) {
			ret = cherokee_balancer_instance (&subconf->val, subconf, srv, &props->balancer);
			if (ret != ret_ok) return ret;
		}
	}

	/* Final checks
	 */
	if (props->balancer == NULL) {
		LOG_CRITICAL_S (CHEROKEE_ERROR_HANDLER_FCGI_BALANCER);
		return ret_error;
	}

	return ret_ok;
}


ret_t
cherokee_handler_fcgi_new (cherokee_handler_t **hdl, void *cnt, cherokee_module_props_t *props)
{
	ret_t ret;
	CHEROKEE_NEW_STRUCT (n, handler_fcgi);

	/* Init the base class
	 */
	cherokee_handler_cgi_base_init (HDL_CGI_BASE(n), cnt, PLUGIN_INFO_HANDLER_PTR(fcgi),
	                                HANDLER_PROPS(props), set_env_pair, read_from_fcgi);

	/* Virtual methods
	 */
	MODULE(n)->init         = (handler_func_init_t) cherokee_handler_fcgi_init;
	MODULE(n)->free         = (module_func_free_t) cherokee_handler_fcgi_free;
	HANDLER(n)->read_post   = (handler_func_read_post_t) cherokee_handler_fcgi_read_post;

	/* Virtual methods: implemented by handler_cgi_base
	 */
	HANDLER(n)->add_headers = (handler_func_add_headers_t) cherokee_handler_cgi_base_add_headers;
	HANDLER(n)->step        = (handler_func_step_t) cherokee_handler_cgi_base_step;

	/* Properties
	 */
	n->post_phase     = fcgi_post_phase_read;
	n->stdin_finished = false;
	n->src_ref        = NULL;

	cherokee_socket_init (&n->socket);
	cherokee_buffer_init (&n->write_buffer);

	ret = cherokee_buffer_ensure_size (&n->write_buffer, 512);
	if (unlikely (ret != ret_ok)) {
		cherokee_handler_cgi_base_free (HDL_CGI_BASE(n));
		cherokee_socket_mrproper (&n->socket);
		cherokee_buffer_mrproper (&n->write_buffer);
		free (n);
		return ret;
	}

	/* Return the object
	 */
	*hdl = HANDLER(n);
	return ret_ok;
}


ret_t
cherokee_handler_fcgi_free (cherokee_handler_fcgi_t *hdl)
{
	TRACE (ENTRIES, "fcgi handler free: %p\n", hdl);

	cherokee_socket_close (&hdl->socket);
	cherokee_socket_mrproper (&hdl->socket);

	cherokee_buffer_mrproper (&hdl->write_buffer);

	return cherokee_handler_cgi_base_free (HDL_CGI_BASE(hdl));
}


static void
fcgi_build_header (FCGI_Header *hdr, cuchar_t type, cushort_t request_id, cuint_t content_length, cuchar_t padding)
{
	hdr->version         = FCGI_VERSION_1;
	hdr->type            = type;
	hdr->requestIdB0     = (cuchar_t) request_id;
	hdr->requestIdB1     = (cuchar_t) (request_id >> 8) & 0xff;
	hdr->contentLengthB0 = (cuchar_t) (content_length % 256);
	hdr->contentLengthB1 = (cuchar_t) (content_length / 256);
	hdr->paddingLength   = padding;
	hdr->reserved        = 0;
}

static void
fcgi_build_request_body (FCGI_BeginRequestRecord *request)
{
	request->body.roleB0      = FCGI_RESPONDER;
	request->body.roleB1      = 0;
	request->body.flags       = 0;
	request->body.reserved[0] = 0;
	request->body.reserved[1] = 0;
	request->body.reserved[2] = 0;
	request->body.reserved[3] = 0;
	request->body.reserved[4] = 0;
}

static void
set_env_pair (cherokee_handler_cgi_base_t *cgi_base,
              const char *key, int key_len,
              const char *val, int val_len)
{
	cuint_t                  content_len;
	cuint_t                  npref;
	cuint_t                  vpref;
	size_t                   total;
	ret_t                    ret;
	unsigned char            prefix[8];
	int                      prefix_len = 0;
	FCGI_BeginRequestRecord  request;
	cherokee_handler_fcgi_t *hdl = HDL_FCGI(cgi_base);
	cherokee_buffer_t       *buf = &hdl->write_buffer;

#ifdef TRACE_ENABLED
	cherokee_buffer_t       *tmp = &HANDLER_THREAD(cgi_base)->tmp_buf2;

	cherokee_buffer_clean   (tmp);
	cherokee_buffer_add     (tmp, key, key_len);
	cherokee_buffer_add_str (tmp, " = \"");
	cherokee_buffer_add     (tmp, val, val_len);
	cherokee_buffer_add_str (tmp, "\"\n");

	TRACE (ENTRIES, "%s", tmp->buf);
#endif

	if ((key_len < 0) || (val_len < 0)) {
		cgi_base->env_error = true;
		return;
	}

	npref = (key_len <= 127) ? 1 : 4;
	vpref = (val_len <= 127) ? 1 : 4;

	if (((size_t)key_len + (size_t)val_len + npref + vpref) > FCGI_MAX_LENGTH) {
		LOG_ERROR_S (CHEROKEE_ERROR_HANDLER_FCGI_PARAMS_SIZE);
		cgi_base->env_error = true;
		return;
	}

	content_len = (cuint_t)((size_t)npref + (size_t)key_len +
	                        (size_t)vpref + (size_t)val_len);
	total       = sizeof(FCGI_Header) + (size_t)content_len;

	ret = cherokee_buffer_ensure_addlen (buf, total);
	if (unlikely (ret != ret_ok)) {
		cgi_base->env_error = true;
		return;
	}

	fcgi_build_header (&request.header, FCGI_PARAMS, FCGI_REQUEST_ID, content_len, 0);
	ret = cherokee_buffer_add (buf, (const char *)&request.header, sizeof(FCGI_Header));
	if (unlikely (ret != ret_ok)) {
		cgi_base->env_error = true;
		return;
	}

	if (key_len <= 127) {
		prefix[prefix_len++] = (unsigned char)key_len;
	} else {
		prefix[prefix_len++] = (unsigned char)(((key_len >> 24) & 0xff) | 0x80);
		prefix[prefix_len++] = (unsigned char)((key_len >> 16) & 0xff);
		prefix[prefix_len++] = (unsigned char)((key_len >> 8)  & 0xff);
		prefix[prefix_len++] = (unsigned char)((key_len >> 0)  & 0xff);
	}

	if (val_len <= 127) {
		prefix[prefix_len++] = (unsigned char)val_len;
	} else {
		prefix[prefix_len++] = (unsigned char)(((val_len >> 24) & 0xff) | 0x80);
		prefix[prefix_len++] = (unsigned char)((val_len >> 16) & 0xff);
		prefix[prefix_len++] = (unsigned char)((val_len >> 8)  & 0xff);
		prefix[prefix_len++] = (unsigned char)((val_len >> 0)  & 0xff);
	}

	ret = cherokee_buffer_add (buf, (const char *)prefix, (size_t)prefix_len);
	if (unlikely (ret != ret_ok)) {
		cgi_base->env_error = true;
		return;
	}

	ret = cherokee_buffer_add (buf, key, (size_t)key_len);
	if (unlikely (ret != ret_ok)) {
		cgi_base->env_error = true;
		return;
	}

	ret = cherokee_buffer_add (buf, val, (size_t)val_len);
	if (unlikely (ret != ret_ok)) {
		cgi_base->env_error = true;
		return;
	}
}


static ret_t
add_extra_fcgi_env (cherokee_handler_fcgi_t *hdl, cuint_t *last_header_offset)
{
	ret_t                            ret;
	cherokee_handler_cgi_base_t     *cgi_base = HDL_CGI_BASE(hdl);
	cherokee_buffer_t                buffer   = CHEROKEE_BUF_INIT;
	cherokee_connection_t           *conn     = HANDLER_CONN(hdl);

	/* POST management
	 */
	if (conn->post.has_info) {
		if (conn->post.encoding == post_enc_regular) {
			ret = cherokee_buffer_add_ullong10 (&buffer, conn->post.len);
			if (unlikely (ret != ret_ok))
				goto error;
			set_env (cgi_base, "CONTENT_LENGTH", buffer.buf, buffer.len);

		} else if (conn->post.encoding == post_enc_chunked) {
			TRACE (ENTRIES",post", "Post: %s\n", "chunked (decoded into STDIN)");
		}
	}

	if (unlikely (cgi_base->env_error)) {
		ret = ret_nomem;
		goto error;
	}

	/* MIND THIS: _Last_ entry
	 */
	*last_header_offset = hdl->write_buffer.len;


	/* SCRIPT_FILENAME = Virtual-to-physical mapping for SCRIPT_NAME.
	 *
	 * Example:
	 *  http://host/folder/script.php/extra?a=b
	 *  Document Root=/docroot
	 *
	 *  SCRIPT_FILENAME = /docroot/script.php
	 */
	if (cherokee_handler_cgi_base_has_env_var (cgi_base, "SCRIPT_FILENAME", 15)) {
		TRACE (ENTRIES, "SCRIPT_FILENAME overridden by %s\n", "configuration");
	} else if (cgi_base->executable.len > 0) {
		set_env (cgi_base, "SCRIPT_FILENAME",
		         cgi_base->executable.buf,
		         cgi_base->executable.len);
	} else {
		cherokee_buffer_clean (&buffer);

		ret = cherokee_buffer_add_buffer (&buffer, &CONN_VSRV(conn)->root);
		if (unlikely (ret != ret_ok))
			goto error;
		ret = cherokee_buffer_add_buffer (&buffer, &conn->request);
		if (unlikely (ret != ret_ok))
			goto error;

		set_env (cgi_base, "SCRIPT_FILENAME", buffer.buf, buffer.len);
	}

	if (unlikely (cgi_base->env_error)) {
		ret = ret_nomem;
		goto error;
	}

	cherokee_buffer_mrproper (&buffer);
	return ret_ok;

error:
	cherokee_buffer_mrproper (&buffer);
	return ret;
}


static ret_t
fixup_padding (cherokee_buffer_t *buf, cuint_t last_header_offset)
{
	ret_t        ret;
	cuint_t      rest;
	cuint_t      pad;
	static char  padding[8] = {0, 0, 0, 0, 0, 0, 0, 0};
	FCGI_Header *last_header;

	if (buf->len <= 0)
		return ret_ok;

	if (buf->len == last_header_offset)
		return ret_ok;

	if ((last_header_offset > buf->len) ||
	    ((buf->len - last_header_offset) < sizeof(FCGI_Header)))
		return ret_error;

	rest = buf->len % 8;
	if (rest == 0)
		return ret_ok;
	pad = 8 - rest;

	ret = cherokee_buffer_ensure_size (buf, buf->len + pad);
	if (unlikely (ret != ret_ok))
		return ret;
	ret = cherokee_buffer_add (buf, padding, pad);
	if (unlikely (ret != ret_ok))
		return ret;

	last_header = (FCGI_Header *) (buf->buf + last_header_offset);
	last_header->paddingLength = pad;

	return ret_ok;
}

static ret_t
add_empty_packet (cherokee_buffer_t *buf, cuint_t type)
{
	FCGI_BeginRequestRecord  request;
	ret_t                    ret;

	fcgi_build_header (&request.header, type, FCGI_REQUEST_ID, 0, 0);
	ret = cherokee_buffer_add (buf, (const char *)&request.header, sizeof(FCGI_Header));
	if (unlikely (ret != ret_ok))
		return ret;

	TRACE (ENTRIES, "empty packet type=%d, len=%d\n", type, buf->len);
	return ret_ok;
}


static ret_t
build_header (cherokee_handler_fcgi_t *hdl)
{
	ret_t                    ret;
	FCGI_BeginRequestRecord  request;
	cuint_t                  last_header_offset   = 0;
	cherokee_buffer_t       *buffer               = &hdl->write_buffer;
	cherokee_connection_t   *conn                 = HANDLER_CONN(hdl);
	cherokee_handler_cgi_base_t *cgi_base         = HDL_CGI_BASE(hdl);

	cherokee_buffer_clean (buffer);

	/* FCGI_BEGIN_REQUEST
	 */
	fcgi_build_header (&request.header, FCGI_BEGIN_REQUEST, FCGI_REQUEST_ID, sizeof(request.body), 0);
	fcgi_build_request_body (&request);

	ret = cherokee_buffer_add (buffer, (const char *)&request, sizeof(FCGI_BeginRequestRecord));
	if (unlikely (ret != ret_ok))
		return ret;
	TRACE (ENTRIES, "Added FCGI_BEGIN_REQUEST, len=%d\n", buffer->len);

	/* Add enviroment variables
	 */
	ret = cherokee_handler_cgi_base_build_envp (cgi_base, conn);
	if (unlikely (ret != ret_ok))
		return ret;

	ret = add_extra_fcgi_env (hdl, &last_header_offset);
	if (unlikely (ret != ret_ok))
		return ret;

	ret = fixup_padding (buffer, last_header_offset);
	if (unlikely (ret != ret_ok))
		return ret;

	/* There are no more parameters
	 */
	ret = add_empty_packet (buffer, FCGI_PARAMS);
	if (unlikely (ret != ret_ok))
		return ret;

	/* No POST?  Chunked and regular bodies are streamed by send_post(),
	 * which emits the terminal empty STDIN record once the body ends.
	 */
	if ((! conn->post.has_info) ||
	    ((conn->post.encoding == post_enc_regular) && (conn->post.len == 0)))
	{
		TRACE (ENTRIES",post", "Post: %s\n", "has no post");
		ret = add_empty_packet (buffer, FCGI_STDIN);
		if (unlikely (ret != ret_ok))
			return ret;
		hdl->stdin_finished = true;
	}

	TRACE (ENTRIES, "Added FCGI_PARAMS, len=%d\n", buffer->len);
	return ret_ok;
}


static ret_t
connect_to_server (cherokee_handler_fcgi_t *hdl)
{
	ret_t                          ret;
	cherokee_connection_t         *conn  = HANDLER_CONN(hdl);
	cherokee_handler_fcgi_props_t *props = HANDLER_FCGI_PROPS(hdl);

	/* Get a reference to the target host
	 */
	if (hdl->src_ref == NULL) {
		ret = cherokee_balancer_dispatch (props->balancer, conn, &hdl->src_ref);
		if (ret != ret_ok)
			return ret;
	}

	/* Try to connect
	 */
	if (hdl->src_ref->type == source_host) {
		ret = cherokee_source_connect_polling (hdl->src_ref, &hdl->socket, conn);
		if ((ret == ret_deny) || (ret == ret_error))
		{
			cherokee_balancer_report_fail (props->balancer, conn, hdl->src_ref);
		}
	} else {
		ret = cherokee_source_interpreter_connect_polling (SOURCE_INT(hdl->src_ref),
		                                                   &hdl->socket, conn);
	}

	return ret;
}


static ret_t
do_send (cherokee_handler_fcgi_t *hdl,
         cherokee_buffer_t       *buffer)
{
	ret_t                  ret;
	size_t                 written = 0;
	cherokee_connection_t *conn    = HANDLER_CONN(hdl);

	ret = cherokee_socket_bufwrite (&hdl->socket, buffer, &written);
	switch (ret) {
	case ret_ok:
		break;
	case ret_eagain:
		if (written > 0)
			break;
		return ret_eagain;
	default:
		conn->error_code = http_bad_gateway;
		return ret_error;
	}

	cherokee_buffer_move_to_begin (buffer, written);
	TRACE (ENTRIES, "sent=%d, remaining=%d\n", written, buffer->len);

	return ret_ok;
}


static ret_t
send_post (cherokee_handler_fcgi_t *hdl,
           cherokee_buffer_t       *buf)
{
	ret_t                  ret;
	int                    prev_buf_len;
	cuint_t                body_len;
	cherokee_connection_t *conn          = HANDLER_CONN(hdl);
	static FCGI_Header     empty_header  = {0,0,0,0,0,0,0,0};

	if (hdl->stdin_finished && cherokee_buffer_is_empty (buf))
		return ret_ok;

	switch (hdl->post_phase) {
	case fcgi_post_phase_read:
		TRACE (ENTRIES",post", "Post %s\n", "read");

		/* Add space for the header, it'll filled out later on..
		 */
		if (cherokee_buffer_is_empty (buf)) {
			ret = cherokee_buffer_add (buf, (const char *)&empty_header, sizeof (FCGI_Header));
			if (unlikely (ret != ret_ok)) {
				conn->error_code = http_internal_error;
				return ret_error;
			}
		}

		/* Take a chunck of post
		 */
		ret = cherokee_post_read (&conn->post, &conn->socket, buf);
		if (ret != ret_ok) {
			cherokee_buffer_clean (buf);
			if ((ret == ret_eagain) || (ret == ret_eof) ||
			    (ret == ret_error))
				return ret;
			conn->error_code = http_internal_error;
			return ret_error;
		}

		TRACE (ENTRIES",post", "Post buffer.len %d\n", buf->len);

		/* Did something, increase timeout
		 */
		cherokee_connection_update_timeout (conn);

		body_len = buf->len - sizeof(FCGI_Header);

		/* Partial chunk reads can produce no output yet.  Wait for more
		 * input instead of sending an unfilled placeholder record.
		 */
		if ((body_len == 0) && (! cherokee_post_read_finished (&conn->post))) {
			cherokee_buffer_clean (buf);
			return ret_eagain;
		}

		if (body_len > FCGI_MAX_LENGTH) {
			/* A decoded chunk can exceed one record; split the body
			 * into FCGI_MAX_LENGTH STDIN records.
			 */
			cherokee_buffer_t framed = CHEROKEE_BUF_INIT;
			char             *body   = buf->buf + sizeof (FCGI_Header);
			size_t            offset = 0;

			while (offset < body_len) {
				FCGI_Header hdr;
				cuint_t     part = (cuint_t) MIN ((size_t)(body_len - offset),
				                                 (size_t)FCGI_MAX_LENGTH);

				fcgi_build_header (&hdr, FCGI_STDIN, FCGI_REQUEST_ID, part, 0);
				ret = cherokee_buffer_add (&framed, (const char *)&hdr,
				                           sizeof (FCGI_Header));
				if (unlikely (ret != ret_ok)) {
					cherokee_buffer_mrproper (&framed);
					cherokee_buffer_clean (buf);
					conn->error_code = http_internal_error;
					return ret_error;
				}
				ret = cherokee_buffer_add (&framed, body + offset, part);
				if (unlikely (ret != ret_ok)) {
					cherokee_buffer_mrproper (&framed);
					cherokee_buffer_clean (buf);
					conn->error_code = http_internal_error;
					return ret_error;
				}
				offset += part;
			}

			if (cherokee_post_read_finished (&conn->post)) {
				ret = add_empty_packet (&framed, FCGI_STDIN);
				if (unlikely (ret != ret_ok)) {
					cherokee_buffer_mrproper (&framed);
					cherokee_buffer_clean (buf);
					conn->error_code = http_internal_error;
					return ret_error;
				}
				hdl->stdin_finished = true;
			}

			cherokee_buffer_swap_buffers (buf, &framed);
			cherokee_buffer_mrproper (&framed);
		} else {
			/* Complete the header
			 */
			fcgi_build_header ((FCGI_Header *)buf->buf, FCGI_STDIN,
			                   FCGI_REQUEST_ID, body_len, 0);

			/* Close STDIN if it was the last chunck.  When the body is
			 * empty the placeholder itself is the terminal STDIN record.
			 */
			if (cherokee_post_read_finished (&conn->post)) {
				if (body_len > 0) {
					ret = add_empty_packet (buf, FCGI_STDIN);
					if (unlikely (ret != ret_ok)) {
						cherokee_buffer_clean (buf);
						conn->error_code = http_internal_error;
						return ret_error;
					}
				}
				hdl->stdin_finished = true;
			}
		}

		hdl->post_phase = fcgi_post_phase_write;

	case fcgi_post_phase_write:
		TRACE (ENTRIES",post", "Post write, buf.len=%d (header len %d)\n", buf->len, sizeof(FCGI_Header));

		if (! cherokee_buffer_is_empty (buf)) {
			prev_buf_len = buf->len;

			ret = do_send (hdl, buf);
			switch (ret) {
			case ret_ok:
				/* Did something, increase timeout
				 */
				if (buf->len < prev_buf_len) {
					cherokee_connection_update_timeout (conn);
				}

				/* Block on back-end write
				 */
				if (! cherokee_buffer_is_empty (buf)) {
					if (fcgi_deactivate_to_polling (hdl, FDPOLL_MODE_WRITE) != ret_ok) {
						if (conn->error_code == http_ok)
							conn->error_code = http_bad_gateway;
						return ret_error;
					}
					return ret_deny;
				}
				break;
			case ret_eagain:
				/* EAGAIN on write */
				if (fcgi_deactivate_to_polling (hdl, FDPOLL_MODE_WRITE) != ret_ok) {
					if (conn->error_code == http_ok)
						conn->error_code = http_bad_gateway;
					return ret_error;
				}
				return ret_deny;
			case ret_eof:
			case ret_error:
				return ret_error;
			default:
				RET_UNKNOWN(ret);
				return ret_error;
			}
		}

		if (! cherokee_post_read_finished (&conn->post)) {
			hdl->post_phase = fcgi_post_phase_read;
			return ret_eagain;
		}

		TRACE (ENTRIES",post", "Post %s\n", "finished");
		return ret_ok;

	default:
		SHOULDNT_HAPPEN;
	}

	return ret_error;
}


ret_t
cherokee_handler_fcgi_init (cherokee_handler_fcgi_t *hdl)
{
	ret_t                              ret;
	cherokee_connection_t             *conn  = HANDLER_CONN(hdl);
	cherokee_handler_cgi_base_props_t *props = HANDLER_CGI_BASE_PROPS(hdl);

	switch (HDL_CGI_BASE(hdl)->init_phase) {
	case hcgi_phase_build_headers:
		TRACE (ENTRIES, "Init: %s\n", "begins");

		/* Extracts PATH_INFO and filename from request uri
		 */
		ret = cherokee_handler_cgi_base_extract_path (HDL_CGI_BASE(hdl), props->check_file);
		if (unlikely (ret < ret_ok)) {
			if (conn->error_code == http_ok)
				conn->error_code = http_internal_error;
			return ret_error;
		}

		/* Build the headers
		 */
		ret = build_header (hdl);
		if (unlikely (ret != ret_ok)) {
			conn->error_code = http_internal_error;
			return ret_error;
		}

		HDL_CGI_BASE(hdl)->init_phase = hcgi_phase_connect;

	case hcgi_phase_connect:
		TRACE (ENTRIES, "Init: %s\n", "connect");

		/* Connect
		 */
		ret = connect_to_server (hdl);
		switch (ret) {
		case ret_ok:
			break;
		case ret_eagain:
			return ret_eagain;
		case ret_deny:
			conn->error_code = http_gateway_timeout;
			return ret_error;
		default:
			conn->error_code = http_service_unavailable;
			return ret_error;
		}

		HDL_CGI_BASE(hdl)->init_phase = hcgi_phase_send_headers;

	case hcgi_phase_send_headers:
		TRACE (ENTRIES, "Init: %s\n", "send_headers");

		/* Send the header
		 */
		ret = do_send (hdl, &hdl->write_buffer);
		if (ret == ret_eagain) {
			if (fcgi_deactivate_to_polling (hdl, FDPOLL_MODE_WRITE) != ret_ok) {
				if (conn->error_code == http_ok)
					conn->error_code = http_bad_gateway;
				return ret_error;
			}
			return ret_eagain;
		}
		if (ret != ret_ok) {
			return ret;
		}

		if (! cherokee_buffer_is_empty (&hdl->write_buffer)) {
			if (fcgi_deactivate_to_polling (hdl, FDPOLL_MODE_WRITE) != ret_ok) {
				if (conn->error_code == http_ok)
					conn->error_code = http_bad_gateway;
				return ret_error;
			}
			return ret_eagain;
		}

		break;
	}

	TRACE (ENTRIES, "Init %s\n", "finishes");

	cherokee_buffer_clean (&hdl->write_buffer);
	return ret_ok;
}


ret_t
cherokee_handler_fcgi_read_post (cherokee_handler_fcgi_t *hdl)
{
	return send_post (hdl, &hdl->write_buffer);
}
