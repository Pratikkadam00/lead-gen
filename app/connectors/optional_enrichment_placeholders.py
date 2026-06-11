from __future__ import annotations


class LoginGatedSourceBlocked:
    enabled = False

    def run(self, *_args, **_kwargs):
        raise PermissionError(
            "This source is disabled. Use an approved API/manual export and do not scrape login-gated pages."
        )


class LinkedInSalesNavigatorPlaceholder(LoginGatedSourceBlocked):
    name = "linkedin_sales_navigator_placeholder"


class ApolloHunterLushaPlaceholder(LoginGatedSourceBlocked):
    name = "apollo_hunter_lusha_placeholder"

