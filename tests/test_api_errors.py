import unittest

from channel_manager.api import classify_http_error, parse_duration, _execute
from channel_manager.errors import ApiError, AuthError, QuotaError


class ErrorMappingTests(unittest.TestCase):
    def test_duration_parsing(self):
        self.assertEqual(parse_duration("PT45S"), 45)
        self.assertEqual(parse_duration("PT1M5S"), 65)
        self.assertEqual(parse_duration("PT1H2M3S"), 3723)
        self.assertEqual(parse_duration("P0D"), 0)
        self.assertEqual(parse_duration(""), 0)

    def test_quota_error_message_is_actionable(self):
        err = classify_http_error(403, "quotaExceeded")
        self.assertIsInstance(err, QuotaError)
        self.assertIn("trend_keywords_max", str(err))

    def test_expired_token_explains_testing_mode_seven_day_expiry(self):
        err = classify_http_error(401, "authError")
        self.assertIsInstance(err, AuthError)
        self.assertIn("7 days", str(err))

    def test_insufficient_permissions(self):
        self.assertIsInstance(classify_http_error(403, "insufficientPermissions"), AuthError)

    def test_other_errors(self):
        self.assertIsInstance(classify_http_error(404, "notFound"), ApiError)


class RetryTests(unittest.TestCase):
    def make_error(self, status, reason="backendError"):
        import httplib2
        from googleapiclient.errors import HttpError

        content = ('{"error": {"errors": [{"reason": "%s"}], "code": %d}}' % (reason, status)).encode()
        return HttpError(httplib2.Response({"status": status}), content)

    class Request:
        def __init__(self, outcomes):
            self.outcomes, self.calls = list(outcomes), 0

        def execute(self):
            self.calls += 1
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    def test_retries_transient_errors_then_succeeds(self):
        req = self.Request([self.make_error(503), self.make_error(500), {"ok": True}])
        sleeps = []
        self.assertEqual(_execute(req, sleep=sleeps.append), {"ok": True})
        self.assertEqual((req.calls, sleeps), (3, [1, 2]))

    def test_does_not_retry_quota_errors(self):
        req = self.Request([self.make_error(403, "quotaExceeded"), {"ok": True}])
        with self.assertRaises(QuotaError):
            _execute(req, sleep=lambda s: None)
        self.assertEqual(req.calls, 1)

    def test_gives_up_after_retries(self):
        req = self.Request([self.make_error(503)] * 5)
        with self.assertRaises(ApiError):
            _execute(req, retries=2, sleep=lambda s: None)
        self.assertEqual(req.calls, 3)


if __name__ == "__main__":
    unittest.main()
