#!/bin/bash

set -e

# remove the pvc from the path (if it has one)
# and append the folder
export download_path=`echo $shared_directory | cut -d ":" -f 2`/"${folder}"

timestamp="$(date +"%Y%m%d%H%M%S-biomodels")"

mkdir -p "${download_path}"
cd "${download_path}"

# check is paths has a value, otherwise download the archive and unzip it
# note: we don't use the archive system because the archive is generated on the
# fly and can make us wait for an unspecified amount of time, which tools can't
# work with
# -> left here for completeness
#
# Note: may not be supported now after biomodels.org migration
if [ -z "$paths" ]; then
    echo Biomodels downloading archive of "${url}" to "${download_path}"
    # use ..="true" and ..="false" here, otherwise aria2c gets confused
    aria2c --retry-wait=2 --max-tries=5 --timeout=300 --max-concurrent-downloads=5 --max-connection-per-server=5 --allow-overwrite="true" --auto-file-renaming="false" --out="$timestamp.omex" "https://biomodels.org/model/download/${url}"
    unzip -o "$timestamp.omex" && rm -vf "$timestamp.omex"
else
    # Move to temporary directory to rename only the downloaded files.
    # Otherwise we risk renaming all files, even ones where the user has used
    # '+' in the file name explicitly
    tempdir=$(mktemp -d)
    echo Biomodels downloading files in "${tempdir}"
    pushd "${tempdir}"
        filelist=$(mktemp)
        echo "Storing file list in ${filelist}"

        # Split paths by ## and checkout each path
        IFS='\'
        for path in $paths; do
            echo Biomodels copy "${path}" to "${download_path}"
            echo "${path}" >> "${filelist}"
        done

        aria2c --retry-wait=2 --max-tries=5 --input-file="${filelist}" --max-concurrent-downloads=5 --max-connection-per-server=5 --allow-overwrite "true" --auto-file-renaming "false"
        rm "${filelist}" -f

        rename -a '+' ' ' *.*

    popd
    mv -v "${tempdir}/"* .
    # directory should be empty, so rmdir will work
    rmdir "${tempdir}"
fi

# fix permissions
chown -R 1000:100 "${download_path}"
