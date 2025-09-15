# common/helpers/glossary_iam_permissions_map.py

"""
Mapping of GCP Dataplex IAM roles to valid actions/permissions for glossaries, categories, terms, and metadata.
This can be used across agents and services to validate role-based access and enforce hybrid governance rules.
"""

ROLE_PERMISSIONS_MAP = {
    "roles/dataplex.dataOwner": [
        # Glossary permissions
        "dataplex.glossaries.create",
        "dataplex.glossaries.get",
        "dataplex.glossaries.list",
        "dataplex.glossaries.update",
        "dataplex.glossaries.delete",

        # Category permissions (including nested categories)
        "dataplex.glossaryCategories.create",
        "dataplex.glossaryCategories.get",
        "dataplex.glossaryCategories.list",
        "dataplex.glossaryCategories.update",
        "dataplex.glossaryCategories.delete",

        # Term permissions (including related terms, synonyms)
        "dataplex.glossaryTerms.create",
        "dataplex.glossaryTerms.get",
        "dataplex.glossaryTerms.list",
        "dataplex.glossaryTerms.update",
        "dataplex.glossaryTerms.delete",

        # Linking permissions
        "dataplex.entryLinks.create",
        "dataplex.entryLinks.delete",
        "dataplex.entryGroups.useSynonymEntryLink",
        "dataplex.entryGroups.useDefinitionEntryLink",
        "dataplex.entries.link",
        "dataplex.glossaryTerms.use",

        # Metadata features
        "dataplex.resourceLabels.create",
        "dataplex.resourceLabels.update",
        "dataplex.resourceLabels.delete",
        "dataplex.resourceDescriptions.create",
        "dataplex.resourceDescriptions.update",
        "dataplex.resourceDescriptions.delete"
    ],

    "roles/dataplex.catalogEditor": [
        # Glossary permissions (read/update only)
        "dataplex.glossaries.get",
        "dataplex.glossaries.list",
        "dataplex.glossaries.update",

        # Category permissions (read/update only)
        "dataplex.glossaryCategories.get",
        "dataplex.glossaryCategories.list",
        "dataplex.glossaryCategories.update",

        # Term permissions (read/update only)
        "dataplex.glossaryTerms.get",
        "dataplex.glossaryTerms.list",
        "dataplex.glossaryTerms.update",

        # Linking permissions
        "dataplex.entryLinks.create",
        "dataplex.entryLinks.delete",
        "dataplex.entryGroups.useSynonymEntryLink",
        "dataplex.entryGroups.useDefinitionEntryLink",
        "dataplex.entries.link",
        "dataplex.glossaryTerms.use",

        # Metadata editing
        "dataplex.resourceLabels.update",
        "dataplex.resourceDescriptions.update"
    ],

    "roles/dataplex.catalogViewer": [
        # Read-only permissions
        "dataplex.glossaries.get",
        "dataplex.glossaries.list",
        "dataplex.glossaryCategories.get",
        "dataplex.glossaryCategories.list",
        "dataplex.glossaryTerms.get",
        "dataplex.glossaryTerms.list",
        "dataplex.glossaryTerms.use",
        "dataplex.entries.link",
        "dataplex.entryGroups.useSynonymEntryLink",
        "dataplex.entryGroups.useDefinitionEntryLink",
        "dataplex.resourceLabels.get",
        "dataplex.resourceDescriptions.get"
    ],

    # Extend here with custom roles if needed
}
