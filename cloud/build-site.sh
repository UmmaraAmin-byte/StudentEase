#!/bin/sh
# Builds the website for Streamlit Community Cloud, which cannot build it itself.
set -eu
cd "$(dirname "$0")/../frontend"
VITE_PATH_PREFIX='/~/+' npx vite build --base '/~/+/app/' --outDir ../cloud/site --emptyOutDir --logLevel warn
# The proxy there drops the security headers, so the page carries the rules itself.
rules="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; base-uri 'self'; form-action 'self'"
sed -i "s|<head>|<head>\n    <meta http-equiv=\"Content-Security-Policy\" content=\"$rules\" />|" ../cloud/site/index.html
