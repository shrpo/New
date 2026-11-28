"""SHRP Core - Pipeline Stages Tests."""

import pytest

from shrp.pipeline.stages import format_response, normalize_input, validate_output


class TestNormalizeInput:
    """Test normalize_input across branches and input types."""

    @pytest.mark.asyncio
    async def test_dict_returned_unchanged(self):
        """A dict input is returned as-is (same object)."""
        data = {"a": 1, "b": 2}
        result = await normalize_input(data)
        assert result == {"a": 1, "b": 2}
        assert result is data

    @pytest.mark.asyncio
    async def test_empty_dict_returned_unchanged(self):
        """An empty dict is returned as-is."""
        data: dict = {}
        result = await normalize_input(data)
        assert result == {}
        assert result is data

    @pytest.mark.asyncio
    async def test_nested_dict_returned_unchanged(self):
        """A nested dict is returned as-is without wrapping."""
        data = {"outer": {"inner": [1, 2, 3]}}
        result = await normalize_input(data)
        assert result is data

    @pytest.mark.asyncio
    async def test_string_wrapped_in_input_key(self):
        """A non-dict string is wrapped under the input key."""
        result = await normalize_input("hello")
        assert result == {"input": "hello"}

    @pytest.mark.asyncio
    async def test_empty_string_wrapped(self):
        """An empty string is wrapped under the input key."""
        result = await normalize_input("")
        assert result == {"input": ""}

    @pytest.mark.asyncio
    async def test_int_wrapped(self):
        """An integer is wrapped under the input key."""
        result = await normalize_input(42)
        assert result == {"input": 42}

    @pytest.mark.asyncio
    async def test_float_wrapped(self):
        """A float is wrapped under the input key."""
        result = await normalize_input(3.14)
        assert result == {"input": 3.14}

    @pytest.mark.asyncio
    async def test_bool_wrapped(self):
        """A boolean is wrapped under the input key."""
        result = await normalize_input(True)
        assert result == {"input": True}

    @pytest.mark.asyncio
    async def test_none_wrapped(self):
        """None is wrapped under the input key."""
        result = await normalize_input(None)
        assert result == {"input": None}

    @pytest.mark.asyncio
    async def test_list_wrapped(self):
        """A list is wrapped under the input key, not merged."""
        data = [1, 2, 3]
        result = await normalize_input(data)
        assert result == {"input": [1, 2, 3]}
        assert result["input"] is data

    @pytest.mark.asyncio
    async def test_tuple_wrapped(self):
        """A tuple is wrapped under the input key."""
        result = await normalize_input((1, 2))
        assert result == {"input": (1, 2)}

    @pytest.mark.asyncio
    async def test_custom_object_wrapped(self):
        """An arbitrary object is wrapped under the input key."""
        obj = object()
        result = await normalize_input(obj)
        assert result == {"input": obj}
        assert result["input"] is obj


class TestValidateOutput:
    """Test validate_output across input types."""

    @pytest.mark.asyncio
    async def test_dict_marked_validated(self):
        """A dict is returned wrapped with validated=True."""
        data = {"x": 1}
        result = await validate_output(data)
        assert result == {"validated": True, "data": {"x": 1}}
        assert result["data"] is data

    @pytest.mark.asyncio
    async def test_empty_dict(self):
        """An empty dict is still marked validated."""
        result = await validate_output({})
        assert result == {"validated": True, "data": {}}

    @pytest.mark.asyncio
    async def test_string(self):
        """A string is wrapped with validated=True."""
        result = await validate_output("text")
        assert result == {"validated": True, "data": "text"}

    @pytest.mark.asyncio
    async def test_int(self):
        """An integer is wrapped with validated=True."""
        result = await validate_output(7)
        assert result == {"validated": True, "data": 7}

    @pytest.mark.asyncio
    async def test_none(self):
        """None is wrapped with validated=True."""
        result = await validate_output(None)
        assert result == {"validated": True, "data": None}

    @pytest.mark.asyncio
    async def test_list(self):
        """A list is wrapped with validated=True."""
        data = [1, 2]
        result = await validate_output(data)
        assert result == {"validated": True, "data": [1, 2]}
        assert result["data"] is data

    @pytest.mark.asyncio
    async def test_validated_flag_is_true(self):
        """The validated flag is always exactly True."""
        result = await validate_output(object())
        assert result["validated"] is True


class TestFormatResponse:
    """Test format_response across input types."""

    @pytest.mark.asyncio
    async def test_dict_wrapped_in_response(self):
        """A dict is wrapped under the response key."""
        data = {"ok": True}
        result = await format_response(data)
        assert result == {"response": {"ok": True}}
        assert result["response"] is data

    @pytest.mark.asyncio
    async def test_string_wrapped(self):
        """A string is wrapped under the response key."""
        result = await format_response("done")
        assert result == {"response": "done"}

    @pytest.mark.asyncio
    async def test_int_wrapped(self):
        """An integer is wrapped under the response key."""
        result = await format_response(0)
        assert result == {"response": 0}

    @pytest.mark.asyncio
    async def test_none_wrapped(self):
        """None is wrapped under the response key."""
        result = await format_response(None)
        assert result == {"response": None}

    @pytest.mark.asyncio
    async def test_list_wrapped(self):
        """A list is wrapped under the response key."""
        data = ["a", "b"]
        result = await format_response(data)
        assert result == {"response": ["a", "b"]}
        assert result["response"] is data

    @pytest.mark.asyncio
    async def test_nested_structure_preserved(self):
        """Nested structures are preserved by reference."""
        data = {"validated": True, "data": [1, {"k": "v"}]}
        result = await format_response(data)
        assert result == {"response": data}
        assert result["response"] is data
