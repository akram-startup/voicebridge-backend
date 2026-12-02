"""Tests for API parsers."""
import pytest
from parsers.openapi_parser import OpenAPIParser
from parsers.soapui_parser import SoapUIParser


# Sample OpenAPI YAML for testing
SAMPLE_OPENAPI_YAML = """
openapi: 3.0.3
info:
  title: Test API
  version: 1.0.0
servers:
  - url: http://localhost:8000/api/v1
paths:
  /items:
    get:
      summary: List items
      operationId: listItems
      parameters:
        - name: limit
          in: query
          schema:
            type: integer
            default: 10
      responses:
        '200':
          description: List of items
          content:
            application/json:
              schema:
                type: array
                items:
                  type: object
    post:
      summary: Create item
      operationId: createItem
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              properties:
                name:
                  type: string
                price:
                  type: number
              required:
                - name
      responses:
        '201':
          description: Item created
  /items/{id}:
    get:
      summary: Get item by ID
      operationId: getItem
      parameters:
        - name: id
          in: path
          required: true
          schema:
            type: integer
      responses:
        '200':
          description: Item details
components:
  schemas:
    Item:
      type: object
      properties:
        id:
          type: integer
        name:
          type: string
        price:
          type: number
"""

# Sample SoapUI XML for testing
SAMPLE_SOAPUI_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<con:soapui-project id="test" name="Test_API" soapui-version="5.7.0" xmlns:con="http://eviware.com/soapui/config">
  <con:interface xsi:type="con:RestService" id="test" name="Test API" type="rest" basePath="/api/v1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
    <con:description>Test API</con:description>
    <con:endpoints>
      <con:endpoint>http://localhost:8000</con:endpoint>
    </con:endpoints>
    <con:resource name="/items" path="/items" id="res1">
      <con:parameters/>
      <con:method name="listItems" id="m1" method="GET">
        <con:description>List items</con:description>
        <con:representation type="RESPONSE">
          <con:status>200</con:status>
        </con:representation>
        <con:request name="Request 1" mediaType="application/json">
          <con:endpoint>http://localhost:8000</con:endpoint>
          <con:parameters>
            <con:entry key="limit" value="10"/>
          </con:parameters>
        </con:request>
      </con:method>
      <con:method name="createItem" id="m2" method="POST">
        <con:description>Create item</con:description>
        <con:representation type="REQUEST">
          <con:mediaType>application/json</con:mediaType>
        </con:representation>
        <con:representation type="RESPONSE">
          <con:status>201</con:status>
        </con:representation>
        <con:request name="Request 1" mediaType="application/json" postQueryString="false">
          <con:endpoint>http://localhost:8000</con:endpoint>
          <con:request>{"name": "test", "price": 10.0}</con:request>
        </con:request>
      </con:method>
    </con:resource>
    <con:resource name="/items/{id}" path="/items/{id}" id="res2">
      <con:parameters>
        <con:parameter>
          <con:name>id</con:name>
          <con:value>1</con:value>
          <con:style>TEMPLATE</con:style>
          <con:description>Item ID</con:description>
        </con:parameter>
      </con:parameters>
      <con:method name="getItem" id="m3" method="GET">
        <con:description>Get item by ID</con:description>
        <con:representation type="RESPONSE">
          <con:status>200</con:status>
        </con:representation>
        <con:request name="Request 1" mediaType="application/json">
          <con:endpoint>http://localhost:8000</con:endpoint>
        </con:request>
      </con:method>
    </con:resource>
  </con:interface>
</con:soapui-project>'''


class TestOpenAPIParser:
    """Tests for OpenAPI parser."""

    def test_parse_basic(self):
        """Test basic parsing."""
        parser = OpenAPIParser(SAMPLE_OPENAPI_YAML)
        assert parser.spec is not None
        assert parser.spec["info"]["title"] == "Test API"

    def test_get_base_url(self):
        """Test base URL extraction."""
        parser = OpenAPIParser(SAMPLE_OPENAPI_YAML)
        base_url = parser.get_base_url()
        assert base_url == "http://localhost:8000/api/v1"

    def test_parse_operations(self):
        """Test operation parsing."""
        parser = OpenAPIParser(SAMPLE_OPENAPI_YAML)
        operations = parser.parse_operations()

        assert len(operations) == 3

        # Check GET /items
        get_items = next(op for op in operations if op.path == "/items" and op.method == "GET")
        assert get_items.operation_id == "listItems"
        assert len(get_items.parameters) == 1
        assert get_items.parameters[0].name == "limit"

        # Check POST /items
        post_items = next(op for op in operations if op.path == "/items" and op.method == "POST")
        assert post_items.operation_id == "createItem"
        assert post_items.request_body is not None
        assert post_items.request_body["schema"]["type"] == "object"

        # Check GET /items/{id}
        get_item = next(op for op in operations if op.path == "/items/{id}" and op.method == "GET")
        assert get_item.operation_id == "getItem"
        assert len(get_item.parameters) == 1
        assert get_item.parameters[0].name == "id"
        assert get_item.parameters[0].in_ == "path"
        assert get_item.parameters[0].required is True

    def test_to_dict(self):
        """Test dictionary conversion."""
        parser = OpenAPIParser(SAMPLE_OPENAPI_YAML)
        result = parser.to_dict()

        assert "info" in result
        assert "base_url" in result
        assert "operations" in result
        assert len(result["operations"]) == 3
        assert "schemas" in result


class TestSoapUIParser:
    """Tests for SoapUI parser."""

    def test_parse_basic(self):
        """Test basic parsing."""
        parser = SoapUIParser(SAMPLE_SOAPUI_XML)
        interface = parser.get_interface()
        assert interface is not None
        assert parser.get_interface_name() == "Test API"

    def test_get_base_url(self):
        """Test base URL extraction."""
        parser = SoapUIParser(SAMPLE_SOAPUI_XML)
        base_url = parser.get_base_url()
        assert base_url == "http://localhost:8000"

    def test_parse_resources(self):
        """Test resource parsing."""
        parser = SoapUIParser(SAMPLE_SOAPUI_XML)
        resources = parser.parse_resources()

        assert len(resources) == 2

        # Check /items resource
        items_resource = next(r for r in resources if r.path == "/items")
        assert len(items_resource.methods) == 2

        # Check /items/{id} resource
        item_resource = next(r for r in resources if r.path == "/items/{id}")
        assert len(item_resource.methods) == 1
        assert len(item_resource.parameters) == 1
        assert item_resource.parameters[0].name == "id"
        assert item_resource.parameters[0].style == "TEMPLATE"

    def test_parse_methods(self):
        """Test method parsing."""
        parser = SoapUIParser(SAMPLE_SOAPUI_XML)
        resources = parser.parse_resources()

        items_resource = next(r for r in resources if r.path == "/items")

        # Check GET method
        get_method = next(m for m in items_resource.methods if m.method == "GET")
        assert get_method.name == "listItems"
        assert len(get_method.parameters) == 1
        assert get_method.parameters[0].name == "limit"

        # Check POST method
        post_method = next(m for m in items_resource.methods if m.method == "POST")
        assert post_method.name == "createItem"
        assert post_method.request_body is not None

    def test_to_dict(self):
        """Test dictionary conversion."""
        parser = SoapUIParser(SAMPLE_SOAPUI_XML)
        result = parser.to_dict()

        assert "info" in result
        assert "base_url" in result
        assert "operations" in result
        assert len(result["operations"]) == 3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])