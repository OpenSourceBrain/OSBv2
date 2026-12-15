-- The workspaces tables as the Flask/OpenAlchemy application created them,
-- captured with `pg_dump --schema-only` from the osb2dev database on 2026-12-14,
-- before the Django application adopted it (tables, sequences, keys and indexes
-- of the workspaces tables only).
--
-- Note the tag association tables: no `id` column and no primary key.
-- Used by tests/test_legacy_database.py.

CREATE TABLE "Workspaceresource" (
    id integer NOT NULL,
    name character varying NOT NULL,
    status character varying NOT NULL,
    timestamp_created timestamp without time zone,
    timestamp_updated timestamp without time zone,
    timestamp_last_opened timestamp without time zone,
    resource_type character varying NOT NULL,
    origin character varying,
    workspace_id integer,
    folder character varying
);

CREATE SEQUENCE "Workspaceresource_id_seq"
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE "Workspaceresource_id_seq" OWNED BY "Workspaceresource".id;

CREATE TABLE osbrepository (
    id integer NOT NULL,
    name character varying NOT NULL,
    summary character varying,
    repository_type character varying NOT NULL,
    content_types character varying NOT NULL,
    auto_sync boolean NOT NULL,
    uri character varying NOT NULL,
    default_context character varying,
    thumbnail character varying,
    user_id character varying,
    timestamp_created timestamp without time zone,
    timestamp_updated timestamp without time zone
);

CREATE SEQUENCE osbrepository_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE osbrepository_id_seq OWNED BY osbrepository.id;

CREATE TABLE osbrepository_tag (
    osbrepository_id integer,
    tag_id integer
);

CREATE TABLE tag (
    id integer NOT NULL,
    tag character varying
);

CREATE SEQUENCE tag_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE tag_id_seq OWNED BY tag.id;

CREATE TABLE volumestorage (
    id integer NOT NULL,
    name character varying NOT NULL
);

CREATE SEQUENCE volumestorage_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE volumestorage_id_seq OWNED BY volumestorage.id;

CREATE TABLE workspace (
    id integer NOT NULL,
    name character varying NOT NULL,
    description character varying NOT NULL,
    timestamp_created timestamp without time zone,
    timestamp_updated timestamp without time zone,
    last_opened_resource_id integer,
    thumbnail character varying,
    user_id character varying,
    publicable boolean NOT NULL,
    featured boolean NOT NULL,
    license character varying,
    volumestorage_id integer
);

CREATE SEQUENCE workspace_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE workspace_id_seq OWNED BY workspace.id;

CREATE TABLE workspace_tag (
    workspace_id integer,
    tag_id integer
);

CREATE TABLE workspacecollaborator (
    id integer NOT NULL,
    user_id character varying NOT NULL,
    workspace_id integer
);

CREATE SEQUENCE workspacecollaborator_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE workspacecollaborator_id_seq OWNED BY workspacecollaborator.id;

CREATE TABLE workspaceimage (
    id integer NOT NULL,
    image character varying NOT NULL,
    workspace_id integer
);

CREATE SEQUENCE workspaceimage_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE workspaceimage_id_seq OWNED BY workspaceimage.id;

ALTER TABLE ONLY "Workspaceresource" ALTER COLUMN id SET DEFAULT nextval('"Workspaceresource_id_seq"'::regclass);

ALTER TABLE ONLY osbrepository ALTER COLUMN id SET DEFAULT nextval('osbrepository_id_seq'::regclass);

ALTER TABLE ONLY tag ALTER COLUMN id SET DEFAULT nextval('tag_id_seq'::regclass);

ALTER TABLE ONLY volumestorage ALTER COLUMN id SET DEFAULT nextval('volumestorage_id_seq'::regclass);

ALTER TABLE ONLY workspace ALTER COLUMN id SET DEFAULT nextval('workspace_id_seq'::regclass);

ALTER TABLE ONLY workspacecollaborator ALTER COLUMN id SET DEFAULT nextval('workspacecollaborator_id_seq'::regclass);

ALTER TABLE ONLY workspaceimage ALTER COLUMN id SET DEFAULT nextval('workspaceimage_id_seq'::regclass);

ALTER TABLE ONLY "Workspaceresource"
    ADD CONSTRAINT "Workspaceresource_pkey" PRIMARY KEY (id);

ALTER TABLE ONLY osbrepository
    ADD CONSTRAINT osbrepository_pkey PRIMARY KEY (id);

ALTER TABLE ONLY tag
    ADD CONSTRAINT tag_pkey PRIMARY KEY (id);

ALTER TABLE ONLY volumestorage
    ADD CONSTRAINT volumestorage_pkey PRIMARY KEY (id);

ALTER TABLE ONLY workspace
    ADD CONSTRAINT workspace_pkey PRIMARY KEY (id);

ALTER TABLE ONLY workspacecollaborator
    ADD CONSTRAINT workspacecollaborator_pkey PRIMARY KEY (id);

ALTER TABLE ONLY workspaceimage
    ADD CONSTRAINT workspaceimage_pkey PRIMARY KEY (id);

CREATE UNIQUE INDEX ix_tag_tag ON tag USING btree (tag);

ALTER TABLE ONLY "Workspaceresource"
    ADD CONSTRAINT "Workspaceresource_workspace_id_fkey" FOREIGN KEY (workspace_id) REFERENCES workspace(id);

ALTER TABLE ONLY osbrepository_tag
    ADD CONSTRAINT osbrepository_tag_osbrepository_id_fkey FOREIGN KEY (osbrepository_id) REFERENCES osbrepository(id);

ALTER TABLE ONLY osbrepository_tag
    ADD CONSTRAINT osbrepository_tag_tag_id_fkey FOREIGN KEY (tag_id) REFERENCES tag(id);

ALTER TABLE ONLY workspace_tag
    ADD CONSTRAINT workspace_tag_tag_id_fkey FOREIGN KEY (tag_id) REFERENCES tag(id);

ALTER TABLE ONLY workspace_tag
    ADD CONSTRAINT workspace_tag_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspace(id);

ALTER TABLE ONLY workspace
    ADD CONSTRAINT workspace_volumestorage_id_fkey FOREIGN KEY (volumestorage_id) REFERENCES volumestorage(id);

ALTER TABLE ONLY workspacecollaborator
    ADD CONSTRAINT workspacecollaborator_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspace(id);

ALTER TABLE ONLY workspaceimage
    ADD CONSTRAINT workspaceimage_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES workspace(id);
