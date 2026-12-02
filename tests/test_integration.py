"""Integration tests for VoiceBridge backend."""
import pytest
import asyncio
import tempfile
import os
from pathlib import Path

# Test the parsers with actual sample files
from parsers.openapi_parser import OpenAPIParser
from parsers.soapui_parser import SoapUIParser


def test_openapi_parser_with_sample():
    """Test OpenAPI parser with the actual sample file."""
    sample_path = Path(__file__).parent.parent.parent / "resources" / "Bob-Fruitlet-Expense.yml"
    assert sample_path.exists(), f"Sample file not found at {sample_path}"

    content = sample_path.read_text()
    parser = OpenAPIParser(content)

    # Check basic parsing
    assert parser.spec is not None
    assert parser.spec["info"]["title"] == "Bob Fruitlet Internal Expense & Procurement API"

    # Check base URL
    base_url = parser.get_base_url()
    assert base_url == "https://pos.bobfruitlet.internal/api/v1"

    # Check operations
    operations = parser.parse_operations()
    assert len(operations) == 5  # 4 endpoints but 5 operations (GET+POST on /expenses)

    # Verify specific operations
    paths_methods = [(op.path, op.method) for op in operations]
    expected = [
        ("/procurement/expenses", "GET"),
        ("/procurement/expenses", "POST"),
        ("/procurement/expenses/{id}", "GET"),
        ("/procurement/expenses/search-by-item", "GET"),
        ("/reports/category-summary", "GET"),
    ]
    for exp in expected:
        assert exp in paths_methods, f"Missing operation: {exp}"

    # Check schemas
    schemas = parser.parse_schemas()
    schema_names = [s.name for s in schemas]
    assert "ExpenseInput" in schema_names
    assert "ExpenseRecord" in schema_names
    assert "CategoryTotal" in schema_names

    # Test to_dict
    result = parser.to_dict()
    assert "operations" in result
    assert len(result["operations"]) == 5
    assert "schemas" in result


def test_soapui_parser_with_sample():
    """Test SoapUI parser with the actual sample file."""
    sample_path = Path(__file__).parent.parent.parent / "resources" / "Bob-Fruitlet-Expense-SoapUI-project.xml"
    assert sample_path.exists(), f"Sample file not found at {sample_path}"

    content = sample_path.read_text()
    parser = SoapUIParser(content)

    # Check basic parsing
    interface = parser.get_interface()
    assert interface is not None
    assert parser.get_interface_name() == "Bob Fruitlet Internal Expense & Procurement API"

    # Check base URL
    base_url = parser.get_base_url()
    assert base_url == "https://pos.bobfruitlet.internal"

    # Check resources
    resources = parser.parse_resources()
    assert len(resources) == 4

    # Check methods
    all_methods = []
    for resource in resources:
        for method in resource.methods:
            all_methods.append((method.path, method.method))

    expected = [
        ("/procurement/expenses", "GET"),
        ("/procurement/expenses", "POST"),
        ("/procurement/expenses/{id}", "GET"),
        ("/procurement/expenses/search-by-item", "GET"),
        ("/reports/category-summary", "GET"),
    ]
    for exp in expected:
        assert exp in all_methods, f"Missing method: {exp}"

    # Test to_dict
    result = parser.to_dict()
    assert "operations" in result
    assert len(result["operations"]) == 5
    assert result["info"]["title"] == "Bob Fruitlet Internal Expense & Procurement API"


def test_both_parsers_produce_compatible_output():
    """Test that both parsers produce compatible output structures."""
    # OpenAPI
    openapi_path = Path(__file__).parent.parent.parent / "resources" / "Bob-Fruitlet-Expense.yml"
    openapi_parser = OpenAPIParser(openapi_path.read_text())
    openapi_result = openapi_parser.to_dict()

    # SoapUI
    soapui_path = Path(__file__).parent.parent.parent / "resources" / "Bob-Fruitlet-Expense-SoapUI-project.xml"
    soapui_parser = SoapUIParser(soapui_path.read_text())
    soapui_result = soapui_parser.to_dict()

    # Both should have same structure
    assert "info" in openapi_result
    assert "info" in soapui_result
    assert "base_url" in openapi_result
    assert "base_url" in soapui_result
    assert "operations" in openapi_result
    assert "operations" in soapui_result
    assert "schemas" in openapi_result
    assert "schemas" in soapui_result

    # Both should have same number of operations
    assert len(openapi_result["operations"]) == len(soapui_result["operations"]) == 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])