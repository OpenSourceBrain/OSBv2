FROM node:20 AS jsbuild


ENV FOLDER=nwb-explorer

WORKDIR $FOLDER/webapp

COPY dependencies/nwb-explorer/webapp/package.json .
COPY dependencies/nwb-explorer/webapp/yarn.lock .
RUN yarn install --network-timeout 1000000000
COPY dependencies/nwb-explorer/webapp/ .
COPY geppetto/GeppettoConfiguration.json GeppettoConfiguration.json
RUN yarn build


###
FROM quay.io/jupyter/base-notebook:python-3.12
ENV NB_UID=jovyan
ENV FOLDER=nwb-explorer
USER root

#

WORKDIR $FOLDER

RUN rm -rf /var/lib/apt/lists
RUN apt-get update -qq &&\
    apt-get install python3-tk python3-setuptools vim nano unzip git g++ libjpeg-dev zlib1g-dev -qq


RUN chown $NB_UID /opt
RUN chown $NB_UID .

# uv is the package manager of NWB Explorer: the Python packages are the ones locked in its uv.lock.
# They are installed in the conda environment of the image, with its Python (the image's, not .python-version).
# The uv cache is a build cache mount, on another file system than the environment, so uv copies from it.
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=$CONDA_DIR \
    UV_PYTHON=$CONDA_DIR/bin/python \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

USER $NB_UID
# The locked dependencies, in a layer rebuilt only when the lock changes.
# --inexact keeps the packages of the image that are not in the lock, such as conda and jupyterhub-singleuser.
# pygeppetto and jupyter-geppetto are left out: they come from the geppetto-meta clone, see below
COPY --chown=$NB_UID:$NB_UID dependencies/nwb-explorer/pyproject.toml dependencies/nwb-explorer/uv.lock ./
RUN --mount=type=cache,target=/home/jovyan/.cache/uv,uid=1000,gid=100 \
    uv sync --locked --inexact --no-dev --no-install-project \
    --no-install-package pygeppetto --no-install-package jupyter-geppetto

COPY --chown=$NB_UID:$NB_UID dependencies/nwb-explorer/ .

# sym link workspace pvc to $FOLDER
RUN mkdir -p /opt/workspace
RUN mkdir -p /opt/home
# pygeppetto and jupyter-geppetto from the geppetto-meta clone, whose branch or tag deploy/values.yaml chooses
COPY --chown=$NB_UID:$NB_UID dependencies/geppetto-meta/pygeppetto /tmp/geppetto-meta/pygeppetto
COPY --chown=$NB_UID:$NB_UID dependencies/geppetto-meta/jupyter-geppetto /tmp/geppetto-meta/jupyter-geppetto
# Installs the application, pygeppetto and jupyter-geppetto, and the settings of the notebook embedded as Python
# console. Node.js builds the notebook extension of jupyter-geppetto. The frontend comes from the jsbuild stage
RUN --mount=type=cache,target=/home/jovyan/.cache/uv,uid=1000,gid=100 \
    --mount=type=bind,from=node:20,source=/usr/local/bin/node,target=/usr/local/bin/node \
    UV_LOCKED=1 python utilities/install.py --npm-skip --no-test --geppetto-meta /tmp/geppetto-meta \
    && rm -rf /tmp/geppetto-meta

# this removes the frame ancestor default cors settings
RUN rm -f ~/.jupyter/*.json

USER root

# RUN chown -R $NB_UID /opt/conda/etc/jupyter/nbconfig

RUN chown $NB_UID .
COPY --from=jsbuild --chown=$NB_UID:$NB_UID $FOLDER/webapp/build webapp/build

USER $NB_UID

RUN rm -Rf $(pwd)/workspace && ln -s /opt/workspace $(pwd)/

CMD ./NWBE