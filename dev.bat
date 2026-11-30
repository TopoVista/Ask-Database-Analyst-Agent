@echo off
REM MetricTrace local development starter (Windows)
REM Starts the FastAPI backend on port 8011 and the Next.js frontend on port 3000.
REM
REM Prerequisites:
REM   - Python 3.11+ with pip
REM   - Node.js 18+ with npm
REM   - pip install -r backend/requirements.txt  (run once)
REM   - npm install inside frontend/              (run once)
REM
REM Environment:
REM   - Backend reads backend/.env  (copy from backend/.env.example)
REM   - Frontend reads frontend/.env.local  (copy from frontend/.env.local.example)
REM
REM Usage:
REM   dev.bat              — start both services
REM   dev.bat backend      — start backend only
REM   dev.bat frontend     — start frontend only
REM   dev.bat migrate      — run database migrations only

setlocal

set ROOT=%~dp0
set BACKEND=%ROOT%backend
set FRONTEND=%ROOT%frontend

if "%1"=="migrate" goto migrate
if "%1"=="backend" goto backend
if "%1"=="frontend" goto frontend

REM ── Default: start both ─────────────────────────────────────────────────────
echo [MetricTrace] Starting backend on http://127.0.0.1:8011 ...
start "MetricTrace Backend" cmd /k "cd /d %BACKEND% && set AUTH_BYPASS=true && python -m uvicorn app.main:app --host 0.0.0.0 --port 8011 --log-level info"

echo [MetricTrace] Waiting 4 seconds for backend to initialise...
timeout /t 4 /nobreak >nul

echo [MetricTrace] Starting frontend on http://localhost:3000 ...
start "MetricTrace Frontend" cmd /k "cd /d %FRONTEND% && npm run dev"

echo.
echo [MetricTrace] Both services started.
echo   Backend:  http://127.0.0.1:8011/health
echo   Frontend: http://localhost:3000
echo   Version:  http://127.0.0.1:8011/api/v1/version
echo.
echo Close the two terminal windows to stop the services.
goto end

:migrate
echo [MetricTrace] Running database migrations...
cd /d %BACKEND%
python -m alembic -c alembic/alembic.ini upgrade head
echo [MetricTrace] Migrations complete.
goto end

:backend
echo [MetricTrace] Starting backend only on http://127.0.0.1:8011 ...
cd /d %BACKEND%
set AUTH_BYPASS=true
python -m uvicorn app.main:app --host 0.0.0.0 --port 8011 --log-level info
goto end

:frontend
echo [MetricTrace] Starting frontend only on http://localhost:3000 ...
cd /d %FRONTEND%
npm run dev
goto end

:end
endlocal
