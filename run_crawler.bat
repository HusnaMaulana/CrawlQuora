@echo off

:loop

python app.py all --scroll-rounds 10 --max-links 20

timeout /t 600

goto loop