"""
Test runner: the "Complete your details" requirement (users.details) is switched off for the
general tests, which create staff and applicants without titles, phones or genders. The tests
of the requirement itself switch it back on with override_settings(REQUIRE_COMPLETE_DETAILS=True).
"""
from django.conf import settings
from django.test.runner import DiscoverRunner


class TamrisTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        settings.REQUIRE_COMPLETE_DETAILS = False
        settings.BROADCAST_IN_BACKGROUND = False  # Admin messages are sent in the test itself
