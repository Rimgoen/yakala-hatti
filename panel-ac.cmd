@echo off
chcp 65001 >nul
rem Sunucudaki n8n panelini bu bilgisayardan açar. Bu pencere açık kaldıkça panel açık; kapatınca kapanır.
rem Panel internete kapalı: yalnız sunucunun iç ağında dinler, buraya SSH tüneliyle gelir.
rem Ayar (ortam değişkeni): YAKALA_SSH = ~/.ssh/config içindeki sunucu kaydının adı (anahtar orada tanımlı),
rem                          YAKALA_N8N_ADRES = n8n'in sunucu tarafındaki adresi (ör. bir kapsayıcının iç IP'si:5678).
set "SUNUCU=%YAKALA_SSH%"
if "%SUNUCU%"=="" set "SUNUCU=sunucu"
set "N8N_IC=%YAKALA_N8N_ADRES%"
if "%N8N_IC%"=="" set "N8N_IC=127.0.0.1:5678"
title Yakala paneli - bu pencereyi is bitene kadar kapatma
echo Tünel açılıyor; tarayıcı 3 saniye sonra http://localhost:15678 adresini açacak.
echo Bitince bu pencereyi kapat.
start "" cmd /c "timeout /t 3 >nul & start http://localhost:15678"
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 15678:%N8N_IC% %SUNUCU%
echo.
echo Tünel kapandı ya da açılamadı (internet, ağın SSH engeli ya da 15678 portu dolu olabilir).
pause
