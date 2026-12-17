from whitenoise.storage import CompressedManifestStaticFilesStorage


class HashedStaticFilesStorage(CompressedManifestStaticFilesStorage):
    """Hashed and compressed files; a file missing from the manifest keeps its plain name."""
    manifest_strict = False
