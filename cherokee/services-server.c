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
static cherokee_buffer_t recvbuf = CHEROKEE_BUF_INIT;

typedef struct {
	const char *buf;
	size_t      len;
	size_t      pos;
} services_reader_t;

static ret_t
reader_int (services_reader_t *r, int *val)
{
	if (r->pos > r->len || r->len - r->pos < sizeof(int)) {
		return ret_error;
	}

	memcpy (val, r->buf + r->pos, sizeof(int));
	r->pos += sizeof(int);
	return ret_ok;
}


static ret_t
reader_align (services_reader_t *r)
{
	while (r->pos & 0x3) {
		if (r->pos >= r->len) {
			return ret_error;
		}
		r->pos += 1;
	}

	return ret_ok;
}


static ret_t
reader_string (services_reader_t *r, char **out)
{
	int    size;
	char  *str;
	ret_t  ret;

	*out = NULL;

	ret = reader_int (r, &size);
	if (unlikely (ret != ret_ok))
		return ret;

	if (unlikely (size < 0) ||
	    unlikely (r->pos > r->len) ||
	    unlikely ((size_t)size + 1 > r->len - r->pos))
	{
		return ret_error;
	}

	if (unlikely (r->buf[r->pos + (size_t)size] != '\0')) {
		return ret_error;
	}

	str = malloc ((size_t)size + 1);
	if (unlikely (str == NULL)) {
		return ret_nomem;
	}

	memcpy (str, r->buf + r->pos, (size_t)size);
	str[size] = '\0';
	r->pos += (size_t)size + 1;

	ret = reader_align (r);
	if (unlikely (ret != ret_ok)) {
		free (str);
		return ret;
	}

	*out = str;
	return ret_ok;
}


ret_t
cherokee_services_server_init (int *client_fd)
{
	int fds[2];

	if (CHEROKEE_ATOMIC_LOAD (&_fd) != -1) {
		LOG_ERRNO (EBUSY, cherokee_err_warning, CHEROKEE_ERROR_SERVER_ALREADY_INIT);
		return ret_error;
	}

	if (cherokee_socketpair (fds, false) < 0) {
		LOG_ERRNO (errno, cherokee_err_warning, CHEROKEE_ERROR_SERVER_CANNOT_SOCKETPAIR);
		return ret_error;
	}

	CHEROKEE_ATOMIC_STORE (&_fd, fds[0]);
	cherokee_fd_set_closexec(fds[0]);

	*client_fd = fds[1];

	return ret_ok;
}


ret_t
cherokee_services_server_free (void)
{
	int fd = CHEROKEE_ATOMIC_LOAD (&_fd);
	if (fd == -1)
		return ret_ok;

	CHEROKEE_ATOMIC_STORE (&_fd, -1);
	cherokee_fd_close (fd);

	return ret_ok;
}


static void
print_argv (char *const *argv)
{
	cuint_t i;

	for (i = 0; argv[i] != NULL; i++) {
		if (i > 0)
			putchar (' ');
		fputs (argv[i], stdout);
	}
}


static void
do_spawn (cherokee_buffer_t *buf, cherokee_services_fdmap_t *fd_map)
{
	int                  n;
	int                  i;
	int                  size;
	uid_t                uid              = (uid_t)-1;
	gid_t                gid              = (gid_t)-1;
	int                  env_inherit      = 0;
	int                  envs             = 0;
	int                  argc             = 0;
	pid_t                child            = -1;
	int                  log_stderr       = 0;
	int                  parse_error      = 0;
	char                *executable       = NULL;
	char               **argv             = NULL;
	char                *log_file         = NULL;
	char                *uid_str          = NULL;
	char                *chroot_dir       = NULL;
	char               **envp             = NULL;
	char                *chdir_dir        = NULL;
	services_reader_t    r;
	cherokee_boolean_t   use_fdmap        = false;

	r.buf = buf->buf;
	r.len = buf->len;
	r.pos = 0;

	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_id_spawn_request))
	{
		parse_error = 1;
		goto cleanup;
	}

	/* 1.- Executable path */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_executable) ||
	    unlikely (reader_string (&r, &executable) != ret_ok) ||
	    unlikely (executable[0] == '\0'))
	{
		parse_error = 1;
		goto cleanup;
	}

	/* 1b.- Argv */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_argv) ||
	    unlikely (reader_int (&r, &argc) != ret_ok) ||
	    unlikely (argc < 1) ||
	    unlikely (argc > SERVICES_MAX_ARGC))
	{
		parse_error = 1;
		goto cleanup;
	}

	argv = calloc ((size_t)argc + 1, sizeof(char *));
	if (unlikely (argv == NULL)) {
		parse_error = 1;
		goto cleanup;
	}

	for (i = 0; i < argc; i++) {
		if (unlikely (reader_string (&r, &argv[i]) != ret_ok)) {
			parse_error = 1;
			goto cleanup;
		}
	}

	/* 2.- UID & GID */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_uid_gid) ||
	    unlikely (reader_string (&r, &uid_str) != ret_ok) ||
	    unlikely (r.len - r.pos < sizeof(uid_t) + sizeof(gid_t)))
	{
		parse_error = 1;
		goto cleanup;
	}
	if (uid_str[0] == '\0') {
		free (uid_str);
		uid_str = NULL;
	}

	memcpy (&uid, r.buf + r.pos, sizeof(uid_t));
	r.pos += sizeof(uid_t);
	memcpy (&gid, r.buf + r.pos, sizeof(gid_t));
	r.pos += sizeof(gid_t);

	/* 3.- Chroot directory */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_chroot) ||
	    unlikely (reader_string (&r, &chroot_dir) != ret_ok))
	{
		parse_error = 1;
		goto cleanup;
	}
	if (chroot_dir[0] == '\0') {
		free (chroot_dir);
		chroot_dir = NULL;
	}

	/* 4.- Chdir directory */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_chdir) ||
	    unlikely (reader_string (&r, &chdir_dir) != ret_ok))
	{
		parse_error = 1;
		goto cleanup;
	}
	if (chdir_dir[0] == '\0') {
		free (chdir_dir);
		chdir_dir = NULL;
	}

	/* 5.- Environment */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_environment) ||
	    unlikely (reader_int (&r, &env_inherit) != ret_ok) ||
	    unlikely (reader_int (&r, &envs) != ret_ok) ||
	    unlikely (envs < 0) ||
	    unlikely (envs > SERVICES_MAX_ARGC))
	{
		parse_error = 1;
		goto cleanup;
	}

	envp = calloc ((size_t)envs + 1, sizeof(char *));
	if (unlikely (envp == NULL)) {
		parse_error = 1;
		goto cleanup;
	}

	for (i = 0; i < envs; i++) {
		if (unlikely (reader_string (&r, &envp[i]) != ret_ok)) {
			parse_error = 1;
			goto cleanup;
		}
	}

	/* 6.- Error log */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_error_log) ||
	    unlikely (reader_int (&r, &size) != ret_ok) ||
	    unlikely (size < 0))
	{
		parse_error = 1;
		goto cleanup;
	}

	if (size > 0) {
		const char *str;

		if (unlikely (r.pos > r.len) ||
		    unlikely ((size_t)size + 1 > r.len - r.pos) ||
		    unlikely (r.buf[r.pos + (size_t)size] != '\0'))
		{
			parse_error = 1;
			goto cleanup;
		}

		str = r.buf + r.pos;
		if (size == 6 && memcmp (str, "stderr", 6) == 0) {
			log_stderr = 1;
		} else if (size >= 5 && memcmp (str, "file,", 5) == 0) {
			log_file = (char *)str + 5;
		}

		r.pos += (size_t)size + 1;
		if (unlikely (reader_align (&r) != ret_ok)) {
			parse_error = 1;
			goto cleanup;
		}
	}

	/* 7.- PID: if not -1, attempt to kill it */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_pid) ||
	    unlikely (reader_int (&r, &size) != ret_ok))
	{
		parse_error = 1;
		goto cleanup;
	}

	if (size > 0) {
		kill (size, SIGTERM);
	}

	/* 8.- FDMap: 0 entries or 3 entries supported */
	if (unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n != (int)service_magic_fdmap) ||
	    unlikely (reader_int (&r, &n) != ret_ok) ||
	    unlikely (n < 0) ||
	    unlikely (n != 0 && n != 3))
	{
		parse_error = 1;
		goto cleanup;
	}

	if (n == 3) {
		int fd_in;
		int fd_out;
		int fd_err;

		if (unlikely (reader_int (&r, &fd_in) != ret_ok) ||
		    unlikely (reader_int (&r, &fd_out) != ret_ok) ||
		    unlikely (reader_int (&r, &fd_err) != ret_ok) ||
		    unlikely (fd_in != 0) || unlikely (fd_out != 1) ||
		    unlikely (fd_err != 2))
		{
			parse_error = 1;
			goto cleanup;
		}
		use_fdmap = true;
	}

	if (unlikely (r.pos != r.len)) {
		parse_error = 1;
		goto cleanup;
	}

	/* Spawn
	 */
	child = fork();
	switch (child) {
	case 0: {
		/* Reset signal handlers */
		cherokee_reset_signals();

		/* Logging */
		if (!use_fdmap && log_file) {
			int fd;
			fd = open (log_file, O_WRONLY | O_APPEND | O_CREAT, 0600);
			if (fd < 0) {
				PRINT_ERROR ("(warning) Couldn't open '%s' for writing..\n", log_file);
			}
			close (STDOUT_FILENO);
			close (STDERR_FILENO);
			dup2 (fd, STDOUT_FILENO);
			dup2 (fd, STDERR_FILENO);
		} else if (!use_fdmap && log_stderr) {
			/* do nothing */
		} else if (!use_fdmap) {
			int tmp_fd;
			tmp_fd = open ("/dev/null", O_WRONLY);

			close (STDOUT_FILENO);
			close (STDERR_FILENO);
			dup2 (tmp_fd, STDOUT_FILENO);
			dup2 (tmp_fd, STDERR_FILENO);
		} else {
			/* Using fdmap */
			dup2 (fd_map->fd_in, STDIN_FILENO);
			dup2 (fd_map->fd_out, STDOUT_FILENO);
			dup2 (fd_map->fd_err, STDERR_FILENO);
			close (fd_map->fd_in);
			close (fd_map->fd_out);
			close (fd_map->fd_err);
		}

		/* Change directory */
		if (chdir_dir != NULL || chroot_dir != NULL) {
			int re = chdir((chdir_dir != NULL) ?
				       chdir_dir : chroot_dir);
			if (re < 0) {
				PRINT_ERROR ("(critical) Couldn't chdir to %s\n",
					     ((chdir_dir != NULL) ?
					      chdir_dir : chroot_dir));
			}
		}

		/* Change root */
		if (chroot_dir != NULL) {
			int re = chroot(chroot_dir);
			if (re < 0) {
				PRINT_ERROR ("(critial) Couldn't chroot to %s\n", chroot_dir);
				exit (1);
			}
		}

		/* Change user & group */
		if (uid_str != NULL) {
			n = initgroups (uid_str, gid);
			if (n == -1) {
				PRINT_ERROR ("(warning) initgroups failed User=%s, GID=%d\n", uid_str, gid);
			}
		}

		if ((int)gid != -1) {
			n = setgid (gid);
			if (n != 0) {
				PRINT_ERROR ("(warning) Couldn't set GID=%d\n", gid);
			}
		}

		if ((int)uid != -1) {
			n = setuid (uid);
			if (n != 0) {
				PRINT_ERROR ("(warning) Couldn't set UID=%d\n", uid);
			}
		}

		/* Clean the incoming buffer */
		cherokee_buffer_mrproper(buf);

		/* Execute directly */
		if (env_inherit) {
			do {
				execv (executable, argv);
			} while (errno == EINTR);
		} else {
			do {
				execve (executable, argv, envp);
			} while (errno == EINTR);
		}

		PRINT_MSG ("(critical) Couldn't spawn '%s'", executable);
		for (i = 0; argv[i] != NULL; i++)
			PRINT_MSG (" '%s'", argv[i]);
		PRINT_MSG ("\n");
		exit (1);
	}

	case -1:
		/* Error */
		PRINT_MSG ("(critical) Couldn't fork(): %s\n", strerror(errno));
		goto cleanup;

	default:
		break;
	}

	/* Return the PID
	 */
	printf ("PID %d: launched '", child);
	print_argv (argv);
	printf ("' with uid=%d, gid=%d, chroot=%s, env=%s\n",
		(int)uid, (int)gid,
		chroot_dir ? chroot_dir : "(null)",
		env_inherit ? "inherited" : "custom");

cleanup:
	if (parse_error) {
		PRINT_MSG ("(warning) Ignoring malformed services spawn request\n");
	}

	/* Unlock worker by sending new PID back
	 */
	cherokee_buffer_mrproper(buf);
	cherokee_buffer_ensure_size(buf, sizeof(int) * 2);
	n = service_id_spawn_reply;
	cherokee_buffer_add        (buf, (char *)&n, sizeof(int));
	n = child;
	cherokee_buffer_add        (buf, (char *)&n, sizeof(int));
	cherokee_services_send(_fd, buf, NULL);

	/* Clean up
	 */
	free (executable);
	if (argv != NULL) {
		for (i = 0; i < argc; i++) {
			free (argv[i]);
		}
		free (argv);
	}
	free (uid_str);
	free (chroot_dir);
	free (chdir_dir);

	if (envp != NULL) {
		for (i = 0; i < envs; i++) {
			free (envp[i]);
		}
		free (envp);
	}
	if (fd_map->fd_in != -1)
		close (fd_map->fd_in);
	if (fd_map->fd_out != -1)
		close (fd_map->fd_out);
	if (fd_map->fd_err != -1)
		close (fd_map->fd_err);
}


ret_t
cherokee_services_server_serve_request (void)
{
	ret_t ret;
	cherokee_services_fdmap_t fd_map = { -1, -1, -1 };

	ret = cherokee_buffer_ensure_size(&recvbuf, SERVICES_MESSAGE_MAX_SIZE);
	if (ret != ret_ok)
		return ret;

	ret = cherokee_services_receive (CHEROKEE_ATOMIC_LOAD (&_fd),
	                                  &recvbuf, &fd_map);
	if (ret != ret_ok)
		return ret;

	if (recvbuf.len < sizeof(int)) {
		return ret_error;
	}

	switch (*((int *)recvbuf.buf)) {
	case service_id_spawn_request:
		do_spawn (&recvbuf, &fd_map);
		return ret_ok;
	}

	return ret_error;
}
