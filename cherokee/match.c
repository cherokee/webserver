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
#include "match.h"

static cherokee_boolean_t
wildcard_char_equal (char pattern, char text, cherokee_boolean_t nocase)
{
	if (pattern == text)
		return cherokee_true;

	if (nocase &&
	    cherokee_ascii_tolower ((unsigned char) pattern) ==
	    cherokee_ascii_tolower ((unsigned char) text)) {
		return cherokee_true;
	}

	return cherokee_false;
}

static ret_t
wildcard_match (const char *pattern, const char *text, cherokee_boolean_t nocase)
{
	const char *p      = pattern;
	const char *t      = text;
	const char *star_p = NULL;
	const char *star_t = NULL;

	while (*t != '\0') {
		if (*p == '*') {
			/* Keep the latest wildcard as the backtrack point. */
			star_p = p++;
			star_t = t;
		} else if (*p == '?') {
			p++;
			t++;
		} else if (*p != '\0' && wildcard_char_equal (*p, *t, nocase)) {
			p++;
			t++;
		} else if (star_p != NULL) {
			/* Let the remembered wildcard consume one more byte. */
			p = star_p + 1;
			t = ++star_t;
		} else {
			return ret_not_found;
		}
	}

	while (*p == '*')
		p++;

	return (*p == '\0') ? ret_ok : ret_not_found;
}

ret_t
cherokee_wildcard_match (const char *pattern, const char *text)
{
	return wildcard_match (pattern, text, false);
}

ret_t
cherokee_wildcard_case_match (const char *pattern, const char *text)
{
	return wildcard_match (pattern, text, true);
}
