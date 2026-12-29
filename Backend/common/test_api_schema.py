"""Regression checks for API contracts generated under strict deployment checks."""
from django.test import SimpleTestCase
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema


class SchemaContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.spec = SchemaGenerator().get_schema(request=None, public=True)
        cls.paths = cls.spec["paths"]
        cls.schemas = cls.spec["components"]["schemas"]

    def test_openapi_is_valid_and_operations_are_distinct(self):
        validate_schema(self.spec)
        operations = [method["operationId"] for path in self.paths.values() for method in path.values()]
        self.assertEqual(len(operations), len(set(operations)))
        self.assertIn("brokers_hosted_callback", operations)
        self.assertIn("information_pages_list", operations)
        self.assertIn("research_list", operations)

    def test_watchlist_operations_have_exact_methods_and_envelopes(self):
        collection = "/api/v1/market/watchlists/{watchlist_id}/instruments/"
        item = collection + "{instrument_id}/"
        self.assertEqual(set(self.paths[collection]), {"post"})
        self.assertEqual(set(self.paths[item]), {"delete"})
        self.assertIn("201", self.paths[collection]["post"]["responses"])
        self.assertIn("instrument", self.schemas["WatchlistInstrumentRequest"]["required"])
        self.assertEqual(self.schemas["WatchlistRemovalData"]["properties"]["removed"]["type"], "boolean")
        self.assertEqual(self.schemas["WatchlistsResponse"]["properties"]["data"]["type"], "array")

    def test_public_landing_copy_is_structured(self):
        properties = self.schemas["PublicOrganization"]["properties"]
        self.assertEqual(properties["landing_copy"]["type"], "object")
        for name in ("logo_url", "brand_color", "welcome_message"):
            self.assertEqual(properties[name]["type"], "string")

    def test_upload_and_no_body_contracts(self):
        upload = self.paths["/api/v1/admin/recommendations/historical/import/"]["post"]
        self.assertIn("multipart/form-data", upload["requestBody"]["content"])
        self.assertEqual(self.schemas["HistoricalFileRequest"]["properties"]["file"]["format"], "binary")
        cancel = self.paths["/api/v1/orders/{order_id}/cancel/"]["post"]
        self.assertNotIn("requestBody", cancel)
        self.assertIn("200", cancel["responses"])

    def test_staged_credentials_are_write_only_and_finish_fields_are_conditional(self):
        for prefix in ("DhanConsentFinish", "PersonalFinish"):
            contract = self.schemas[prefix + "AuthorizationRequest"]
            self.assertNotIn("attempt_id", contract["required"])
            for field in ("api_key", "api_secret"):
                self.assertIn(field, contract["required"])
                self.assertTrue(contract["properties"][field]["writeOnly"])
