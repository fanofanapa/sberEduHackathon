#!/usr/bin/env python3"

from app.json_parser import parse_json_robust
from app.schemas import LLMGenerationResponse, LLMRegenerationResponse, LLMValidationResponse

def test_generation():
    text = '{"analysis":"test","variants":[{"number":1,"task":"hello","answer":null}]}'
    r = parse_json_robust(text, LLMGenerationResponse)
    assert r.analysis == "test"
    assert len(r.variants) == 1
    assert r.variants[0].number == 1
    assert r.variants[0].task == "hello"
    print("Test 1 passed: generation")

def test_markdown():
    text = '```json\n{"analysis":"test","variants":[{"number":1,"task":"hello","answer":null}]}\n```'
    r = parse_json_robust(text, LLMGenerationResponse)
    assert r.analysis == "test"
    print("Test 2 passed: markdown")

def test_invalid_escape():
    text = '{"analysis":"test","variants":[{"number":1,"task":"hello\\$","answer":null}]}'
    r = parse_json_robust(text, LLMGenerationResponse)
    assert r.variants[0].task == "hello$"
    print("Test 3 passed: invalid escape")

def test_regeneration():
    text = '{"variant":{"number":2,"task":"hi","answer":null}}'
    r = parse_json_robust(text, LLMRegenerationResponse)
    assert r.variant.number == 2
    print("Test 4 passed: regeneration")

def test_validation():
    text = '{"checks":{"solvability":{"passed":true,"score":80,"detail":"ok"}},"overall_score":80,"passed":true,"warnings":[],"recommendations":[]}'
    r = parse_json_robust(text, LLMValidationResponse)
    assert r.overall_score == 80
    assert r.checks["solvability"].passed is True
    print("Test 5 passed: validation")

def test_validation_invalid_escape():
    text = '{"checks":{"solvability":{"passed":true,"score":80,"detail":"\\$ ok"}},"overall_score":80,"passed":true,"warnings":[],"recommendations":[]}'
    r = parse_json_robust(text, LLMValidationResponse)
    assert r.checks["solvability"].detail == "$ ok"
    print("Test 6 passed: validation invalid escape")

def test_truncated():
    # Missing one closing brace for the outer object
    text = '{"analysis":"test","variants":[{"number":1,"task":"hello","answer":null}]}'
    text = text[:-1]  # remove the last }
    r = parse_json_robust(text, LLMGenerationResponse)
    assert r.variants[0].number == 1
    print("Test 7 passed: truncated braces")

def main():
    test_generation()
    test_markdown()
    test_invalid_escape()
    test_regeneration()
    test_validation()
    test_validation_invalid_escape()
    test_truncated()
    print("\nAll parser tests PASSED")

if __name__ == "__main__":
    main()
