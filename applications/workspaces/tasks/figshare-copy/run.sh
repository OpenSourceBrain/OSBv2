#!/bin/bash

set -e

# remove the pvc from the path (if it has one)
# and append the folder
export download_path=`echo $shared_directory | cut -d ":" -f 2`/"${folder}"

mkdir -p "${download_path}"
cd "${download_path}"

filelist=$(mktemp)

# if a file url is passed
if echo "${url}" | grep -E "https://" 2>&1 > /dev/null
then
    echo Figshare copy "${url}" to "${download_path}"
    echo "${url}" > "${filelist}"
else
    # if the article id is passed, download all files
    echo Figshare copy all files of article "${url}" to "${download_path}"
    curl -X GET "https://api.figshare.com/v2/articles/${url}/files" | tr "}" "\n" | grep -Eo "https://ndownloader.figshare.com/files/[[:digit:]]+" > "${filelist}"
fi

# ndownloader.figshare.com rejects aria2's default request signature (#1010):
#  - User-Agent "aria2/..."          -> 403 from figshare's AWS WAF
#  - any "Want-Digest: ..." header   -> 403 from figshare's AWS WAF
#  - a Cookie header ending in ";"   -> 502 from figshare's nginx. aria2 always
#    formats stored cookies as "name=value;", and figshare sets fig_tracker_client
#    on the first response, so every following request of the run would fail.
#    A user-supplied Cookie header replaces aria2's built-in one.
aria2_opts=(--user-agent="OSBv2-figshare-copy" --header="Cookie: osb=1")
if aria2c --help=no-want-digest-header 2>/dev/null | grep -q -- "--no-want-digest-header"
then
    aria2_opts+=(--no-want-digest-header)
else
    # aria2 < 1.37: an empty user-supplied header replaces the built-in one
    aria2_opts+=(--header="Want-Digest:")
fi

# multiple downloads concurrently, with multiple connections to the server
# overwrite files if they are downloaded again
aria2c "${aria2_opts[@]}" --retry-wait=2 --max-tries=5 --input-file="${filelist}" --max-concurrent-downloads=5 --max-connection-per-server=5 --allow-overwrite "true" --auto-file-renaming "false"

# delete the file list
rm "${filelist}" -f

# fix permissions
chown -R 1000:100 "${download_path}"
