@echo off
rem Quarry command-line shim: forwards to quarry-cli.exe one folder up.
"%~dp0..\quarry-cli.exe" %*
