/* -*- Mode: C; tab-width: 8; indent-tabs-mode: t; c-basic-offset: 8 -*- */

/* Cherokee
 *
 * Authors:
 *      Alvaro Lopez Ortega <alvaro@alobbs.com>
 *      Daniel Silverstone <dsilvers@digital-scurf.org>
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
#include "services.h"
#include "logger_writer.h"
#include "util.h"

#include <unistd.h>
#include <signal.h>

#define ENTRIES "services,spawn,spawner"

static int _fd = -1;
CHEROKEE_MUTEX_T          (client_mutex);

ret_t
cherokee_services_client_init (int client_fd)
{
	if (_fd != -1) {
		LOG_ERRNO (EBUSY, cherokee_err_warning, CHEROKEE_ERROR_CLIENT_ALREADY_INIT);
		return ret_error;
	}

	/* Monitor mutex */
	CHEROKEE_MUTEX_INIT (&client_mutex, CHEROKEE_MUTEX_FAST);

	_fd = client_fd;

	cherokee_fd_set_closexec(_fd);

	return ret_ok;
}


ret_t
cherokee_services_client_free (void)
{
	if (_fd == -1)
		return ret_ok;

	CHEROKEE_MUTEX_DESTROY (&client_mutex);

	cherokee_fd_close (_fd);
	_fd = -1;

	return ret_ok;
}


static ret_t
add_int (cherokee_buffer_t *buf, int val)
{
	return cherokee_buffer_add (buf, (char *)&val, sizeof(int));
}


static ret_t
align4 (cherokee_buffer_t *buf)
{
	ret_t ret = ret_ok;

	while (buf->len & 0x3) {
		ret = cherokee_buffer_add_char (buf, '\0');
		if (unlikely (ret != ret_ok)) {
			return ret;
		}
	}

	return ret_ok;
}


static ret_t
add_block (cherokee_buffer_t *buf, const char *str, size_t len)
{
	ret_t ret;
	int   len_i;

	if (unlikely (len > SERVICES_MESSAGE_MAX_SIZE)) {
		return ret_nomem;
	}

	len_i = (int)len;

	ret = add_int (buf, len_i);
	if (unlikely (ret != ret_ok))
		return ret;

	ret = cherokee_buffer_add (buf, str, len);
	if (unlikely (ret != ret_ok))
		return ret;

	ret = cherokee_buffer_add_char (buf, '\0');
	if (unlikely (ret != ret_ok))
		return ret;

	return align4 (buf);
}


static ret_t
write_logger (cherokee_buffer_t        *buf,
	      cherokee_logger_writer_t *error_writer)
{
	int val;

	/* No writer
	 */
	if (error_writer == NULL) {
		goto nothing;
	}

	switch (error_writer->type) {
	case cherokee_logger_writer_stderr:
		return add_block (buf, "stderr", 6);
	case cherokee_logger_writer_file:
		if (unlikely (error_writer->filename.len > SERVICES_MESSAGE_MAX_SIZE)) {
			return ret_nomem;
		}
		val = (int)error_writer->filename.len + 5;
		if (unlikely (add_int (buf, val) != ret_ok))
			return ret_error;
		if (unlikely (cherokee_buffer_add (buf, "file,", 5) != ret_ok))
			return ret_error;
		if (unlikely (cherokee_buffer_add_buffer (buf, &error_writer->filename) != ret_ok))
			return ret_error;
		if (unlikely (cherokee_buffer_add_char (buf, '\0') != ret_ok))
			return ret_error;
		return align4 (buf);
	default:
		goto nothing;
	}

nothing:
	val = 0;
	return add_int (buf, val);
}


ret_t
cherokee_services_client_spawn (const char                *executable,
                                char *const               *argv,
                                cherokee_buffer_t         *user,
                                uid_t                      uid,
                                gid_t                      gid,
                                cherokee_buffer_t         *chroot,
                                cherokee_buffer_t         *chdir,
                                int                        env_inherited,
                                char                     **envp,
                                cherokee_logger_writer_t  *error_writer,
                                pid_t                     *pid_ret,
                                cherokee_services_fdmap_t *fd_map)
{
	char             **n;
	int                pid_new;
	int                k;
	int                phase;
	int                envs     = 0;
	int                argc     = 0;
	ret_t              ret;
	cherokee_buffer_t  tmp      = CHEROKEE_BUF_INIT;

	if (unlikely (executable == NULL || argv == NULL || argv[0] == NULL)) {
		return ret_error;
	}

	/* Check it's initialized
	 */
	if (_fd == -1) {
		TRACE (ENTRIES, "Spawner is not active. Returning: %s\n", executable);
		return ret_deny;
	}

	/* Lock the monitor mutex
	 */
	k = CHEROKEE_MUTEX_TRY_LOCK (&client_mutex);
	if (k) {
		return ret_eagain;
	}

	for (n = (char **)argv; *n != NULL; n++) {
		argc += 1;
		if (unlikely (argc > SERVICES_MAX_ARGC)) {
			ret = ret_nomem;
			goto error;
		}
	}

	/* Build the string
	 * The first character of each block is a mark.
	 */
	ret = cherokee_buffer_ensure_size (&tmp, SERVICES_MESSAGE_MAX_SIZE);
	if (unlikely (ret != ret_ok))
		goto error;

	phase = (int)service_id_spawn_request;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;

	/* 1.- Executable */
	phase = service_magic_executable;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = add_block (&tmp, executable, strlen(executable));
	if (unlikely (ret != ret_ok))
		goto error;

	/* 1b.- Argv */
	phase = service_magic_argv;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = add_int (&tmp, argc);
	if (unlikely (ret != ret_ok))
		goto error;
	for (n = (char **)argv; *n != NULL; n++) {
		ret = add_block (&tmp, *n, strlen(*n));
		if (unlikely (ret != ret_ok))
			goto error;
	}

	/* 2.- UID & GID */
	phase = service_magic_uid_gid;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = add_block (&tmp, user->buf, user->len);
	if (unlikely (ret != ret_ok))
		goto error;

	ret = cherokee_buffer_add (&tmp, (char *)&uid, sizeof(uid_t));
	if (unlikely (ret != ret_ok))
		goto error;
	ret = cherokee_buffer_add (&tmp, (char *)&gid, sizeof(gid_t));
	if (unlikely (ret != ret_ok))
		goto error;

	/* 3.- Chroot directory */
	phase = service_magic_chroot;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = add_block (&tmp, chroot->buf, chroot->len);
	if (unlikely (ret != ret_ok))
		goto error;

	/* 4.- Chdir directory */
	phase = service_magic_chdir;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = add_block (&tmp, chdir->buf, chdir->len);
	if (unlikely (ret != ret_ok))
		goto error;

	/* 5.- Environment */
	phase = service_magic_environment;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;

	for (n = envp; *n; n++) {
		envs ++;
		if (unlikely (envs > SERVICES_MAX_ARGC)) {
			ret = ret_nomem;
			goto error;
		}
	}

	ret = add_int (&tmp, env_inherited);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = add_int (&tmp, envs);
	if (unlikely (ret != ret_ok))
		goto error;

	for (n = envp; *n; n++) {
		ret = add_block (&tmp, *n, strlen(*n));
		if (unlikely (ret != ret_ok))
			goto error;
	}

	/* 6.- Error log */
	phase = service_magic_error_log;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;

	ret = write_logger (&tmp, error_writer);
	if (unlikely (ret != ret_ok))
		goto error;

	/* 7.- PID (will be closed by the other side if not -1) */
	phase = service_magic_pid;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	ret = cherokee_buffer_add (&tmp, (char *)pid_ret, sizeof(int));
	if (unlikely (ret != ret_ok))
		goto error;

	/* 8.- FD Map */
	phase = service_magic_fdmap;
	ret = add_int (&tmp, phase);
	if (unlikely (ret != ret_ok))
		goto error;
	if (fd_map != NULL) {
		ret = add_int (&tmp, 3);
		if (unlikely (ret != ret_ok))
			goto error;
		ret = add_int (&tmp, 0);
		if (unlikely (ret != ret_ok))
			goto error;
		ret = add_int (&tmp, 1);
		if (unlikely (ret != ret_ok))
			goto error;
		ret = add_int (&tmp, 2);
		if (unlikely (ret != ret_ok))
			goto error;
	} else {
		ret = add_int (&tmp, 0);
		if (unlikely (ret != ret_ok))
			goto error;
	}

	/* Send it to the services server in the main cherokee process
	 */
	if (unlikely (tmp.len > SERVICES_MESSAGE_MAX_SIZE)) {
		LOG_ERROR_S (CHEROKEE_ERROR_SERVICES_SPAWN_TOO_LARGE);
		ret = ret_nomem;
		goto error;
	}

	ret = cherokee_services_send(_fd, &tmp, fd_map);
	cherokee_buffer_mrproper (&tmp);

	if (ret != ret_ok) {
		ret = ret_error;
		goto error;
	}

	ret = cherokee_buffer_ensure_size (&tmp, SERVICES_MESSAGE_MAX_SIZE);
	if (unlikely (ret != ret_ok))
		goto error;

	/* Wait for the PID
	 */
	ret = cherokee_services_receive(_fd, &tmp, NULL);
	if (ret != ret_ok) {
		ret = ret_error;
		goto error;
	}

	if (tmp.len != (sizeof(int) * 2)) {
		ret = ret_error;
		goto error;
	}

	if (*((int *)tmp.buf) != service_id_spawn_reply) {
		ret = ret_error;
		goto error;
	}

	pid_new = *(((int *)tmp.buf)+1);

	if (pid_new == -1) {
		TRACE(ENTRIES, "Could not get the PID of: '%s'\n", executable);
		ret = ret_error;
		goto error;
	}

	if (*pid_ret == pid_new) {
		TRACE(ENTRIES, "Could not the new PID, previously it was %d\n", *pid_ret);
		ret = ret_error;
		goto error;
	}

	TRACE(ENTRIES, "Successfully launched PID=%d\n", pid_new);
	*pid_ret = pid_new;

	CHEROKEE_MUTEX_UNLOCK (&client_mutex);
	cherokee_buffer_mrproper (&tmp);
	return ret_ok;

error:
	CHEROKEE_MUTEX_UNLOCK (&client_mutex);
	cherokee_buffer_mrproper (&tmp);
	return ret;
}
