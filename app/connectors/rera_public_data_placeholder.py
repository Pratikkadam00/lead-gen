from __future__ import annotations


class ReraPublicDataPlaceholderConnector:
    name = "rera_public_data_placeholder"
    enabled = False

    def run(self, *_args, **_kwargs):
        raise PermissionError(
            "RERA source is disabled until a portal-specific compliance review is completed."
        )

