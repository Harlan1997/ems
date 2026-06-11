"""Tests for health checker."""
from pathlib import Path

from ems.profile import Profile, ToolEntry, LicenseConfig
from ems.checker import check_profile, check_tool, check_license


class TestCheckTool:
    def test_existing_path(self, tmp_path):
        tool_dir = tmp_path / "bin"
        tool_dir.mkdir()
        tool = ToolEntry(name="test", path=str(tool_dir))
        results = check_tool(tool)
        assert any(r.passed for r in results)

    def test_missing_path(self):
        tool = ToolEntry(name="test", path="/nonexistent/path")
        results = check_tool(tool)
        assert any(not r.passed for r in results)

    def test_existing_executable(self, tmp_path):
        tool_dir = tmp_path / "bin"
        tool_dir.mkdir()
        exe = tool_dir / "mytool"
        exe.write_text("#!/bin/bash\necho hello")
        exe.chmod(0o755)
        tool = ToolEntry(name="test", path=str(tool_dir), executable="mytool")
        results = check_tool(tool)
        assert all(r.passed for r in results)


class TestCheckLicense:
    def test_no_server(self):
        lic = LicenseConfig(server="", port=27000)
        results = check_license(lic)
        assert len(results) > 0
        assert any(r.severity == "warning" for r in results)

    def test_unreachable_server(self):
        lic = LicenseConfig(server="192.0.2.1", port=1)
        results = check_license(lic, timeout=0.1)
        # Should have at least one result about the license check
        assert len(results) > 0


class TestCheckProfile:
    def test_full_check(self, tmp_path):
        tool_dir = tmp_path / "bin"
        tool_dir.mkdir()
        profile = Profile(
            name="test",
            tools=[ToolEntry(name="t", path=str(tool_dir))],
            license=LicenseConfig(server=""),
        )
        report = check_profile(profile)
        assert report.total > 0

    def test_report_properties(self, tmp_path):
        tool_dir = tmp_path / "bin"
        tool_dir.mkdir()
        profile = Profile(
            name="test",
            tools=[ToolEntry(name="t", path=str(tool_dir))],
        )
        report = check_profile(profile)
        assert report.passed_count >= 0
        assert report.failed_count >= 0
        assert report.total == report.passed_count + report.failed_count
