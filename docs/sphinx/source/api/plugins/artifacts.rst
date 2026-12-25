``col.database`` (artifact paths)
=================================

Store and resolve paths to files a plugin writes under the run folder. Plugins
should not write files in no-artifacts mode. See :doc:`/guides/output_artifacts`.

.. autofunction:: colosseum.database.stored_artifact_path

.. autofunction:: colosseum.database.resolve_stored_artifact
