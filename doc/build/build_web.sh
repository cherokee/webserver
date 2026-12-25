#!/bin/sh
# Build the site layout for cherokee-project.com. Extra arguments are
# passed to build.py (for example --base-url https://.../doc/).
exec python3 "$(dirname "$0")/build.py" --site "$@"
