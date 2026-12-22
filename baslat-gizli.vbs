' Oturum acilinca n8n'i pencere gostermeden baslatir. Windows Baslangic klasorundeki kisayol bunu cagirir.
' Klasor adi Turkce harf iceriyor: Goreli yol cmd'de bulunamiyor, bu yuzden tam yol kullaniliyor.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
klasor = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = klasor
sh.Run "cmd /c """"" & klasor & "\baslat.cmd"" >> """ & klasor & "\n8n.log"" 2>&1""", 0, False
