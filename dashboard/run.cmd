@echo off
setlocal
set DIR=%~dp0
set JAVA_HOME=D:\\exe\\jdk21\\jdk-21.0.13.1+2
"%JAVA_HOME%\bin\javac" -encoding UTF-8 -d "%DIR%backend\classes" "%DIR%backend\src\DashServer.java" || exit /b 1
"%JAVA_HOME%\bin\java" -Xmx256m -cp "%DIR%backend\classes" DashServer --port 8901 --web "%DIR%frontend" --data "%DIR%data\webdata.json"
