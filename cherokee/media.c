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
#include "media.h"
#include "trace.h"

#include <errno.h>
#include <limits.h>
#include <unistd.h>

#include <libavformat/avformat.h>
#include <libavcodec/avcodec.h>
#include <libavutil/avutil.h>
#include <libavutil/log.h>

#define ENTRIES "streaming"

#define MEDIA_CACHE_MAX_ENTRIES    512
#define MEDIA_CACHE_MAX_BYTES      (4 * 1024 * 1024)
#define MEDIA_SEEK_CACHE_MAX       64
#define MEDIA_AVIO_BUFFER_SIZE     32768
#define MEDIA_SEEK_SCAN_PACKETS    32

#define MEDIA_FORMAT_WHITELIST     "mov,matroska,ogg,mp3,flac,wav,aac"
#define MEDIA_PROTOCOL_WHITELIST   "__cherokee_no_protocol__"
#define MEDIA_PROBESIZE_STR        "2097152"
#define MEDIA_ANALYZEDURATION_STR  "2000000"
#define MEDIA_MAX_STREAMS_STR      "32"


typedef struct {
	int64_t  time_us;
	uint64_t byte_offset;
} media_seek_cache_t;

typedef struct media_cache_entry_s {
	cherokee_media_identity_t id;
	cherokee_media_info_t     info;

	media_seek_cache_t        seeks[MEDIA_SEEK_CACHE_MAX];
	cuint_t                   seek_count;
	cuint_t                   seek_next;

	struct media_cache_entry_s *prev;
	struct media_cache_entry_s *next;
} media_cache_entry_t;

typedef struct {
	int     fd;
	int     alt_fd;
	int64_t pos;
	int64_t size;
} media_avio_t;

typedef struct {
	AVFormatContext *fmt;
	AVIOContext     *avio;
	media_avio_t     io;
} media_format_t;


#ifdef HAVE_PTHREAD
static CHEROKEE_MUTEX_T (_media_cache_mutex);
#endif

static media_cache_entry_t *_cache_head = NULL;
static media_cache_entry_t *_cache_tail = NULL;
static cuint_t              _cache_count = 0;
static size_t               _cache_bytes = 0;
static cherokee_boolean_t   _cache_initialized = false;


void
cherokee_media_cache_init (void)
{
	if (_cache_initialized) {
		return;
	}

	CHEROKEE_MUTEX_INIT (&_media_cache_mutex, CHEROKEE_MUTEX_FAST);
	_cache_initialized = true;

	/* Probe failures are reported through TRACE only. */
	av_log_set_level (AV_LOG_QUIET);
}


static cherokee_boolean_t
media_identity_equal (const cherokee_media_identity_t *a,
                      const cherokee_media_identity_t *b)
{
	return ((a->dev   == b->dev)   &&
	        (a->ino   == b->ino)   &&
	        (a->size  == b->size)  &&
	        (a->mtime == b->mtime));
}


ret_t
cherokee_media_identity_from_fd (int fd, cherokee_media_identity_t *id)
{
	struct stat st;

	if ((fd < 0) || (id == NULL)) {
		return ret_error;
	}

	if (fstat (fd, &st) != 0) {
		return ret_error;
	}

	id->dev   = st.st_dev;
	id->ino   = st.st_ino;
	id->size  = st.st_size;
	id->mtime = st.st_mtime;

	return ret_ok;
}


static ret_t
media_verify_fd (int fd, const cherokee_media_identity_t *id)
{
	struct stat st;

	if (fstat (fd, &st) != 0) {
		return ret_error;
	}

	if (! S_ISREG (st.st_mode)) {
		return ret_error;
	}

	if ((st.st_dev   != id->dev)   ||
	    (st.st_ino   != id->ino)   ||
	    (st.st_size  != id->size)  ||
	    (st.st_mtime != id->mtime))
	{
		return ret_error;
	}

	return ret_ok;
}


/* AVIO callbacks.  The file descriptor position is never touched: reads
 * use pread() with a private position in media_avio_t.
 */
static int
media_avio_read (void *opaque, uint8_t *buf, int buf_size)
{
	media_avio_t *io = (media_avio_t *)opaque;
	ssize_t       re;
	size_t        to_read;
	int64_t       remaining;

	if ((io == NULL) || (buf == NULL) || (buf_size <= 0)) {
		return AVERROR (EINVAL);
	}

	if ((io->pos < 0) || (io->pos >= io->size)) {
		return AVERROR_EOF;
	}

	remaining = io->size - io->pos;
	to_read   = ((int64_t)buf_size < remaining) ? (size_t)buf_size : (size_t)remaining;
	if (to_read == 0) {
		return AVERROR_EOF;
	}

	if ((int64_t)(off_t)io->pos != io->pos) {
		return AVERROR (EOVERFLOW);
	}

#ifdef HAVE_PREAD
	do {
		re = pread (io->fd, buf, to_read, (off_t)io->pos);
	} while ((re < 0) && (errno == EINTR));
#else
	if (io->alt_fd < 0) {
		return AVERROR (EBADF);
	}
	if (lseek (io->alt_fd, (off_t)io->pos, SEEK_SET) < 0) {
		return AVERROR (errno ? errno : EIO);
	}
	do {
		re = read (io->alt_fd, buf, to_read);
	} while ((re < 0) && (errno == EINTR));
#endif

	if (re == 0) {
		return AVERROR_EOF;
	}
	if (re < 0) {
		return AVERROR (errno ? errno : EIO);
	}

	io->pos += (int64_t)re;
	return (int)re;
}


static int64_t
media_avio_seek (void *opaque, int64_t offset, int whence)
{
	media_avio_t *io = (media_avio_t *)opaque;
	int64_t       base;
	int64_t       newpos;

	if (io == NULL) {
		return AVERROR (EINVAL);
	}

	if (whence & AVSEEK_SIZE) {
		return io->size;
	}

	whence &= ~AVSEEK_FORCE;

	switch (whence) {
	case SEEK_SET:
		base = 0;
		break;
	case SEEK_CUR:
		base = io->pos;
		break;
	case SEEK_END:
		base = io->size;
		break;
	default:
		return AVERROR (EINVAL);
	}

	if (offset < 0) {
		if (offset < -base) {
			return AVERROR (EINVAL);
		}
		newpos = base + offset;
	} else {
		if (base > (INT64_MAX - offset)) {
			return AVERROR (EOVERFLOW);
		}
		newpos = base + offset;
	}

	if (newpos < 0) {
		return AVERROR (EINVAL);
	}

	io->pos = newpos;
	return newpos;
}


#ifndef HAVE_PREAD
static int
media_open_alt_fd (int fd, const cherokee_media_identity_t *id)
{
	static const char *paths[] = {"/proc/self/fd/%d", "/dev/fd/%d"};
	char path[64];
	size_t i;

	for (i = 0; i < sizeof (paths) / sizeof (paths[0]); i++) {
		struct stat st;
		int         alt;

		snprintf (path, sizeof (path), paths[i], fd);
		alt = open (path, O_RDONLY | O_BINARY, 0);
		if (alt < 0) {
			continue;
		}

		if ((fstat (alt, &st) == 0) &&
		    S_ISREG (st.st_mode) &&
		    (st.st_dev   == id->dev)   &&
		    (st.st_ino   == id->ino)   &&
		    (st.st_size  == id->size)  &&
		    (st.st_mtime == id->mtime))
		{
			return alt;
		}

		close (alt);
	}

	return -1;
}
#endif


static void
media_format_close (media_format_t *mf)
{
	if (mf->fmt != NULL) {
		avformat_close_input (&mf->fmt);
	}

	if (mf->avio != NULL) {
		av_freep (&mf->avio->buffer);
		avio_context_free (&mf->avio);
	}

#ifndef HAVE_PREAD
	if (mf->io.alt_fd >= 0) {
		close (mf->io.alt_fd);
	}
#endif

	mf->io.alt_fd = -1;
}


static ret_t
media_format_open (int fd, const cherokee_media_identity_t *id, media_format_t *mf)
{
	AVFormatContext *ctx = NULL;
	AVDictionary    *opts = NULL;
	unsigned char   *buffer;
	int              re;
	ret_t            ret = ret_ok;

	memset (mf, 0, sizeof (media_format_t));

	mf->io.fd     = fd;
	mf->io.alt_fd = -1;
	mf->io.pos    = 0;

	if (id->size < 0) {
		return ret_error;
	}
	if ((uint64_t)id->size > (uint64_t)INT64_MAX) {
		return ret_error;
	}
	mf->io.size = (int64_t)id->size;

#ifndef HAVE_PREAD
	mf->io.alt_fd = media_open_alt_fd (fd, id);
	if (mf->io.alt_fd < 0) {
		return ret_error;
	}
#endif

	buffer = av_malloc (MEDIA_AVIO_BUFFER_SIZE);
	if (buffer == NULL) {
		ret = ret_nomem;
		goto error;
	}

	mf->avio = avio_alloc_context (buffer, MEDIA_AVIO_BUFFER_SIZE, 0,
	                               &mf->io, media_avio_read, NULL,
	                               media_avio_seek);
	if (mf->avio == NULL) {
		av_freep (&buffer);
		ret = ret_nomem;
		goto error;
	}

	re = av_dict_set (&opts, "format_whitelist", MEDIA_FORMAT_WHITELIST, 0);
	if (re >= 0) {
		re = av_dict_set (&opts, "protocol_whitelist", MEDIA_PROTOCOL_WHITELIST, 0);
	}
	if (re >= 0) {
		re = av_dict_set (&opts, "enable_drefs", "0", 0);
	}
	if (re >= 0) {
		re = av_dict_set (&opts, "probesize", MEDIA_PROBESIZE_STR, 0);
	}
	if (re >= 0) {
		re = av_dict_set (&opts, "analyzeduration", MEDIA_ANALYZEDURATION_STR, 0);
	}
	if (re >= 0) {
		re = av_dict_set (&opts, "max_streams", MEDIA_MAX_STREAMS_STR, 0);
	}
	if (re < 0) {
		ret = ret_nomem;
		goto error;
	}

	ctx = avformat_alloc_context();
	if (ctx == NULL) {
		ret = ret_nomem;
		goto error;
	}

	ctx->pb = mf->avio;
	ctx->flags |= AVFMT_FLAG_CUSTOM_IO;

	re = avformat_open_input (&ctx, "", NULL, &opts);
	if (re < 0) {
		TRACE (ENTRIES, "media open failed: %d\n", re);
		mf->fmt = NULL;
		ret = ret_error;
		goto error;
	}

	mf->fmt = ctx;
	av_dict_free (&opts);
	return ret_ok;

error:
	av_dict_free (&opts);
	media_format_close (mf);
	return ret;
}


static void
media_info_init (cherokee_media_info_t *info,
                 const cherokee_media_identity_t *id)
{
	memset (info, 0, sizeof (cherokee_media_info_t));
	if (id != NULL) {
		info->id = *id;
	}
	info->probed      = false;
	info->duration_us = CHEROKEE_MEDIA_DURATION_UNKNOWN;
	info->bit_rate    = 0;
}


static ret_t
media_run_probe (int fd,
                 const cherokee_media_identity_t *id,
                 cherokee_media_info_t *info)
{
	media_format_t mf;
	ret_t          ret;
	int            re;
	cuint_t        i;

	ret = media_format_open (fd, id, &mf);
	if (ret != ret_ok) {
		return ret;
	}

	re = avformat_find_stream_info (mf.fmt, NULL);
	if (re < 0) {
		TRACE (ENTRIES, "media stream info failed: %d\n", re);
		media_format_close (&mf);
		return ret_error;
	}

	info->probed      = true;
	info->duration_us = CHEROKEE_MEDIA_DURATION_UNKNOWN;
	info->bit_rate    = 0;
	info->has_video   = false;
	info->has_audio   = false;
	info->format[0]   = '\0';

	if (mf.fmt->duration > 0) {
		info->duration_us = mf.fmt->duration;
	}
	if (mf.fmt->bit_rate > 0) {
		info->bit_rate = mf.fmt->bit_rate;
	}
	if ((mf.fmt->iformat != NULL) && (mf.fmt->iformat->name != NULL)) {
		snprintf (info->format, sizeof (info->format), "%s",
		          mf.fmt->iformat->name);
	}

	for (i = 0; i < mf.fmt->nb_streams; i++) {
		AVStream *st = mf.fmt->streams[i];

		if ((st == NULL) || (st->codecpar == NULL)) {
			continue;
		}

		if (st->codecpar->codec_type == AVMEDIA_TYPE_VIDEO) {
			if (! (st->disposition & AV_DISPOSITION_ATTACHED_PIC)) {
				info->has_video = true;
			}
		} else if (st->codecpar->codec_type == AVMEDIA_TYPE_AUDIO) {
			info->has_audio = true;
		}
	}

	media_format_close (&mf);
	return ret_ok;
}


static ret_t
media_run_seek (int fd,
                const cherokee_media_identity_t *id,
                int64_t time_us,
                uint64_t *byte_offset)
{
	media_format_t     mf;
	AVPacket          *pkt = NULL;
	ret_t              ret;
	int                re;
	int                i;
	uint64_t           offset = 0;
	cherokee_boolean_t found = false;

	ret = media_format_open (fd, id, &mf);
	if (ret != ret_ok) {
		return ret;
	}

	re = avformat_find_stream_info (mf.fmt, NULL);
	if (re < 0) {
		TRACE (ENTRIES, "media stream info failed: %d\n", re);
		ret = ret_error;
		goto out;
	}

	re = avformat_seek_file (mf.fmt, -1, INT64_MIN,
	                         time_us, time_us, AVSEEK_FLAG_BACKWARD);
	if (re < 0) {
		re = av_seek_frame (mf.fmt, -1, time_us, AVSEEK_FLAG_BACKWARD);
	}
	if (re < 0) {
		TRACE (ENTRIES, "media seek failed: %d\n", re);
		ret = ret_not_found;
		goto out;
	}

	avformat_flush (mf.fmt);

	pkt = av_packet_alloc();
	if (pkt == NULL) {
		ret = ret_nomem;
		goto out;
	}

	for (i = 0; i < MEDIA_SEEK_SCAN_PACKETS; i++) {
		re = av_read_frame (mf.fmt, pkt);
		if (re < 0) {
			break;
		}

		if ((pkt->pos >= 0) &&
		    ((uint64_t)pkt->pos < (uint64_t)mf.io.size))
		{
			offset = (uint64_t)pkt->pos;
			found  = true;
			av_packet_unref (pkt);
			break;
		}

		av_packet_unref (pkt);
	}

	if (! found) {
		int64_t tell = avio_tell (mf.fmt->pb);

		if ((tell >= 0) && ((uint64_t)tell < (uint64_t)mf.io.size)) {
			offset = (uint64_t)tell;
			found  = true;
		}
	}

	if (! found || (offset >= (uint64_t)id->size)) {
		ret = ret_not_found;
		goto out;
	}

	*byte_offset = offset;
	ret = ret_ok;

out:
	if (pkt != NULL) {
		av_packet_free (&pkt);
	}
	media_format_close (&mf);
	return ret;
}


static void
media_cache_touch (media_cache_entry_t *entry)
{
	if ((entry == NULL) || (_cache_head == entry)) {
		return;
	}

	if (entry->prev != NULL) {
		entry->prev->next = entry->next;
	} else {
		_cache_head = entry->next;
	}

	if (entry->next != NULL) {
		entry->next->prev = entry->prev;
	} else {
		_cache_tail = entry->prev;
	}

	entry->prev = NULL;
	entry->next = _cache_head;
	if (_cache_head != NULL) {
		_cache_head->prev = entry;
	}
	_cache_head = entry;
	if (_cache_tail == NULL) {
		_cache_tail = entry;
	}
}


static void
media_cache_unlink (media_cache_entry_t *entry)
{
	if (entry->prev != NULL) {
		entry->prev->next = entry->next;
	} else {
		_cache_head = entry->next;
	}

	if (entry->next != NULL) {
		entry->next->prev = entry->prev;
	} else {
		_cache_tail = entry->prev;
	}

	entry->prev = NULL;
	entry->next = NULL;
}


static media_cache_entry_t *
media_cache_find (const cherokee_media_identity_t *id)
{
	media_cache_entry_t *entry = _cache_head;

	while (entry != NULL) {
		if (media_identity_equal (&entry->id, id)) {
			return entry;
		}
		entry = entry->next;
	}

	return NULL;
}


static void
media_cache_evict_one (void)
{
	media_cache_entry_t *entry = _cache_tail;

	if (entry == NULL) {
		return;
	}

	media_cache_unlink (entry);
	_cache_count--;
	_cache_bytes -= sizeof (media_cache_entry_t);
	free (entry);
}


static void
media_cache_store (const cherokee_media_identity_t *id,
                   const cherokee_media_info_t *info)
{
	media_cache_entry_t *entry;

	CHEROKEE_MUTEX_LOCK (&_media_cache_mutex);

	entry = media_cache_find (id);
	if (entry != NULL) {
		entry->info    = *info;
		entry->info.id = *id;
		media_cache_touch (entry);
		CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
		return;
	}

	while ((_cache_count >= MEDIA_CACHE_MAX_ENTRIES) ||
	       ((_cache_count > 0) &&
	        (_cache_bytes + sizeof (media_cache_entry_t) > MEDIA_CACHE_MAX_BYTES)))
	{
		media_cache_evict_one ();
	}

	if (_cache_bytes + sizeof (media_cache_entry_t) > MEDIA_CACHE_MAX_BYTES) {
		CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
		return;
	}

	entry = malloc (sizeof (media_cache_entry_t));
	if (entry == NULL) {
		CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
		return;
	}

	memset (entry, 0, sizeof (media_cache_entry_t));
	entry->id     = *id;
	entry->info   = *info;
	entry->info.id = *id;

	entry->prev = NULL;
	entry->next = _cache_head;
	if (_cache_head != NULL) {
		_cache_head->prev = entry;
	}
	_cache_head = entry;
	if (_cache_tail == NULL) {
		_cache_tail = entry;
	}

	_cache_count++;
	_cache_bytes += sizeof (media_cache_entry_t);

	CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
}


ret_t
cherokee_media_probe (int fd,
                      const cherokee_media_identity_t *id,
                      cherokee_media_info_t *out)
{
	media_cache_entry_t   *entry;
	cherokee_media_info_t  info;
	ret_t                  ret;
	cherokee_boolean_t     hit = false;

	if ((fd < 0) || (id == NULL) || (out == NULL)) {
		return ret_error;
	}

	media_info_init (&info, id);

	CHEROKEE_MUTEX_LOCK (&_media_cache_mutex);
	entry = media_cache_find (id);
	if (entry != NULL) {
		*out = entry->info;
		media_cache_touch (entry);
		hit = true;
	}
	CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);

	if (hit) {
		TRACE (ENTRIES, "media probe cache hit: probed=%d\n", out->probed);
		return ret_ok;
	}

	if (media_verify_fd (fd, id) != ret_ok) {
		return ret_error;
	}

	ret = media_run_probe (fd, id, &info);
	if (ret == ret_nomem) {
		return ret_nomem;
	}
	if (ret != ret_ok) {
		TRACE (ENTRIES, "media probe failed: %d\n", ret);
		info.probed      = false;
		info.duration_us = CHEROKEE_MEDIA_DURATION_UNKNOWN;
		info.bit_rate    = 0;
		info.has_video   = false;
		info.has_audio   = false;
		info.format[0]   = '\0';
	}

	media_cache_store (id, &info);
	*out = info;
	return ret_ok;
}


ret_t
cherokee_media_seek (int fd,
                     const cherokee_media_identity_t *id,
                     int64_t time_us,
                     uint64_t *byte_offset)
{
	media_cache_entry_t   *entry;
	cherokee_media_info_t  info;
	uint64_t               offset = 0;
	int64_t                duration_us;
	cherokee_boolean_t     have_duration = false;
	ret_t                  ret;
	cuint_t                i;

	if ((fd < 0) || (id == NULL) || (byte_offset == NULL) || (time_us < 0)) {
		return ret_not_found;
	}

	if (id->size <= 0) {
		return ret_not_found;
	}

	CHEROKEE_MUTEX_LOCK (&_media_cache_mutex);
	entry = media_cache_find (id);
	if (entry != NULL) {
		if (! entry->info.probed) {
			CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
			return ret_not_found;
		}

		duration_us   = entry->info.duration_us;
		have_duration = (duration_us >= 0);

		for (i = 0; i < entry->seek_count; i++) {
			if (entry->seeks[i].time_us == time_us) {
				*byte_offset = entry->seeks[i].byte_offset;
				media_cache_touch (entry);
				CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
				return ret_ok;
			}
		}
		CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);
	} else {
		CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);

		ret = cherokee_media_probe (fd, id, &info);
		if (ret != ret_ok) {
			return ret;
		}
		if (! info.probed) {
			return ret_not_found;
		}

		duration_us   = info.duration_us;
		have_duration = (duration_us >= 0);
	}

	if (have_duration && (time_us >= duration_us)) {
		return ret_not_found;
	}

	if (media_verify_fd (fd, id) != ret_ok) {
		return ret_error;
	}

	ret = media_run_seek (fd, id, time_us, &offset);
	if (ret != ret_ok) {
		return ret;
	}

	if ((uint64_t)id->size <= offset) {
		return ret_not_found;
	}

	CHEROKEE_MUTEX_LOCK (&_media_cache_mutex);
	entry = media_cache_find (id);
	if ((entry != NULL) && entry->info.probed) {
		if (entry->seek_count < MEDIA_SEEK_CACHE_MAX) {
			entry->seeks[entry->seek_count].time_us     = time_us;
			entry->seeks[entry->seek_count].byte_offset = offset;
			entry->seek_count++;
		} else {
			entry->seeks[entry->seek_next].time_us     = time_us;
			entry->seeks[entry->seek_next].byte_offset = offset;
			entry->seek_next = (entry->seek_next + 1) % MEDIA_SEEK_CACHE_MAX;
		}
		media_cache_touch (entry);
	}
	CHEROKEE_MUTEX_UNLOCK (&_media_cache_mutex);

	*byte_offset = offset;
	return ret_ok;
}
