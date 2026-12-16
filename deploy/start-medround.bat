@echo off
rem MedRound 起動用バッチ（Windows）。タスクスケジューラの「コンピューターの起動時」に登録して使う例
rem   操作: 新しい操作 → プログラム: このファイルのフルパス / 開始: MedRound のフォルダ
cd /d "%~dp0.."
if not exist data mkdir data
set MEDROUND_HOST=0.0.0.0
set MEDROUND_PORT=8080
rem set MEDROUND_BACKUP_DIR=\nas\medround-backup
".venv\Scripts\python.exe" manage.py run >> data\server.log 2>&1
