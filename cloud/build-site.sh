#!/bin/sh
# Builds the website for Streamlit Community Cloud, which cannot build it itself.
set -eu
cd "$(dirname "$0")/../frontend"
VITE_PATH_PREFIX='/~/+' npx vite build --base '/~/+/app/' --outDir ../cloud/site --emptyOutDir --logLevel warn
