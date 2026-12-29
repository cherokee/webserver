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
#include "accept_encoding.h"
#include "encoder.h"
#include "header.h"

#define ENTRIES "encoder"


static cherokee_boolean_t
is_ows (char c)
{
	return (c == ' ') || (c == '\t');
}

static void
skip_ows (const char **p, const char *end)
{
	while ((*p < end) && is_ows (**p)) {
		(*p)++;
	}
}

static char
lower_char (char c)
{
	if ((c >= 'A') && (c <= 'Z')) {
		return (char)(c - 'A' + 'a');
	}
	return c;
}

static cherokee_boolean_t
token_is (const char *token, cuint_t token_len,
          const char *word,  cuint_t word_len)
{
	cuint_t i;

	if (token_len != word_len) {
		return false;
	}

	for (i = 0; i < token_len; i++) {
		if (lower_char (token[i]) != lower_char (word[i])) {
			return false;
		}
	}

	return true;
}

/* Parse a qvalue (0..1 with at most three decimals) into 0..1000.
 * Returns false for malformed or out-of-range values.
 */
static cherokee_boolean_t
parse_qvalue (const char **pp, const char *end, int *quality)
{
	const char *p = *pp;
	int         int_part;
	int         frac = 0;
	int         digits = 0;
	int         i;

	if (p >= end) {
		return false;
	}

	if ((*p != '0') && (*p != '1')) {
		return false;
	}

	int_part = *p - '0';
	p++;

	if ((p < end) && (*p == '.')) {
		p++;
		while ((p < end) && (*p >= '0') && (*p <= '9')) {
			if (digits >= 3) {
				return false;
			}
			frac = frac * 10 + (*p - '0');
			digits++;
			p++;
		}
		if (digits == 0) {
			return false;
		}
		for (i = digits; i < 3; i++) {
			frac *= 10;
		}
		if ((int_part == 1) && (frac != 0)) {
			return false;
		}
		*quality = int_part * 1000 + frac;
	} else {
		*quality = int_part * 1000;
	}

	*pp = p;
	return true;
}

/* Parse one comma-separated entry and always advance *pp past the next
 * comma.  Returns true with the token and weight only for a complete,
 * well-formed entry; malformed entries are skipped.
 */
static cherokee_boolean_t
parse_entry (const char **pp, const char *end,
             const char **token, cuint_t *token_len, int *weight)
{
	const char        *p = *pp;
	const char        *ts, *te;
	cherokee_boolean_t has_q = false;
	cherokee_boolean_t valid = true;
	int                quality = 1000;

	skip_ows (&p, end);

	ts = p;
	while ((p < end) && (*p != ',') && (*p != ';')) {
		p++;
	}
	te = p;
	while ((te > ts) && is_ows (te[-1])) {
		te--;
	}
	if (ts == te) {
		valid = false;
	}

	while (valid && (p < end) && (*p == ';')) {
		const char *ns, *ne;
		const char *vs, *ve;
		const char *qp;

		p++;
		skip_ows (&p, end);

		ns = p;
		while ((p < end) && (*p != '=') && (*p != ';') && (*p != ',')) {
			p++;
		}
		ne = p;
		while ((ne > ns) && is_ows (ne[-1])) {
			ne--;
		}

		if ((ns == ne) || (p >= end) || (*p != '=')) {
			valid = false;
			break;
		}

		if (! token_is (ns, (cuint_t)(ne - ns), "q", 1)) {
			valid = false;
			break;
		}
		if (has_q) {
			valid = false;
			break;
		}

		p++;
		skip_ows (&p, end);

		vs = p;
		while ((p < end) && (*p != ';') && (*p != ',')) {
			p++;
		}
		ve = p;
		while ((ve > vs) && is_ows (ve[-1])) {
			ve--;
		}

		qp = vs;
		if (! parse_qvalue (&qp, ve, &quality) || (qp != ve)) {
			valid = false;
			break;
		}
		has_q = true;
	}

	if (valid && (p < end) && (*p != ',') && (*p != ';')) {
		valid = false;
	}

	/* Always advance past the current entry. */
	while ((p < end) && (*p != ',')) {
		p++;
	}
	if ((p < end) && (*p == ',')) {
		p++;
	}
	*pp = p;

	if (! valid) {
		return false;
	}

	*token     = ts;
	*token_len = (cuint_t)(te - ts);
	*weight    = quality;
	return true;
}


int
cherokee_accept_encoding_coding_priority (const char *coding, cuint_t coding_len)
{
	if (coding == NULL) {
		return 0;
	}
	if (token_is (coding, coding_len, "br", 2) ||
	    token_is (coding, coding_len, "brotli", 6)) {
		return CHEROKEE_ENCODER_PRIORITY_BROTLI;
	}
	if (token_is (coding, coding_len, "zstd", 4)) {
		return CHEROKEE_ENCODER_PRIORITY_ZSTD;
	}
	if (token_is (coding, coding_len, "gzip", 4) ||
	    token_is (coding, coding_len, "x-gzip", 6)) {
		return CHEROKEE_ENCODER_PRIORITY_GZIP;
	}
	if (token_is (coding, coding_len, "deflate", 7)) {
		return CHEROKEE_ENCODER_PRIORITY_DEFLATE;
	}
	return 0;
}


int
cherokee_accept_encoding_quality (cherokee_header_t *hdr,
                                  const char        *coding,
                                  cuint_t            coding_len)
{
	int                explicit_q = -1;
	int                wild_q     = -1;
	cherokee_boolean_t explicit_seen = false;
	cherokee_boolean_t wild_seen     = false;
	cherokee_boolean_t target_gzip;
	cherokee_boolean_t target_brotli;
	cint_t             fields;
	cint_t             field_index;

	if ((hdr == NULL) || (coding == NULL)) {
		return -1;
	}

	target_gzip   = token_is (coding, coding_len, "gzip", 4);
	target_brotli = token_is (coding, coding_len, "br", 2) ||
	                token_is (coding, coding_len, "brotli", 6);

	fields = cherokee_header_known_count (hdr, header_accept_encoding);
	for (field_index = 0; field_index < fields; field_index++) {
		char       *value     = NULL;
		cuint_t     value_len = 0;
		const char *end;
		const char *p;

		if (cherokee_header_get_known_at (hdr, header_accept_encoding,
		                                  (cuint_t)field_index,
		                                  &value, &value_len) != ret_ok)
		{
			continue;
		}

		p   = value;
		end = value + value_len;

		while (p < end) {
			const char        *token = NULL;
			cuint_t            token_len = 0;
			int                weight = 1000;
			cherokee_boolean_t matched;

			if (! parse_entry (&p, end, &token, &token_len, &weight)) {
				continue;
			}

			matched = false;
			if (token_is (token, token_len, "*", 1)) {
				wild_seen = true;
				wild_q    = weight;
				matched   = true;
			}

			if (target_brotli) {
				matched = token_is (token, token_len, "br", 2);
			} else if (target_gzip) {
				matched = token_is (token, token_len, "gzip", 4) ||
				          token_is (token, token_len, "x-gzip", 6);
			} else {
				matched = token_is (token, token_len, coding, coding_len);
			}

			if (matched) {
				explicit_seen = true;
				explicit_q    = weight;
			}

			UNUSED (matched);
		}
	}

	if (explicit_seen) {
		return explicit_q;
	}
	if (wild_seen) {
		return wild_q;
	}

	return -1;
}
