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

#ifndef CHEROKEE_MEDIA_H
#define CHEROKEE_MEDIA_H

#include "common-internal.h"

#include <sys/types.h>
#include <sys/stat.h>
#include <time.h>

#define CHEROKEE_MEDIA_FORMAT_MAX 32
#define CHEROKEE_MEDIA_DURATION_UNKNOWN (-1)

typedef struct {
	dev_t  dev;
	ino_t  ino;
	off_t  size;
	time_t mtime;
} cherokee_media_identity_t;

typedef struct {
	cherokee_media_identity_t id;
	cherokee_boolean_t        probed;
	int64_t                   duration_us;
	int64_t                   bit_rate;
	cherokee_boolean_t        has_video;
	cherokee_boolean_t        has_audio;
	char                      format[CHEROKEE_MEDIA_FORMAT_MAX];
} cherokee_media_info_t;

void  cherokee_media_cache_init       (void);
ret_t cherokee_media_identity_from_fd (int fd, cherokee_media_identity_t *id);
ret_t cherokee_media_probe            (int fd, const cherokee_media_identity_t *id,
                                       cherokee_media_info_t *out);
ret_t cherokee_media_seek             (int fd, const cherokee_media_identity_t *id,
                                       int64_t time_us, uint64_t *byte_offset);

#endif /* CHEROKEE_MEDIA_H */
