from __future__ import annotations


class GoogleMapsPlaceholderConnector:
    name = "google_maps_placeholder"
    enabled = False

    def run(self, *_args, **_kwargs):
        raise PermissionError(
            "Google Maps scraping is disabled. Use official APIs or manual compliant exports only."
        )

