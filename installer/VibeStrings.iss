; VibeStrings installer (Inno Setup 6): VST3 and CLAP plug-ins, standalone application, and the exported instruments. Windows x64.
;
; From the root of the repository, after building the plug-in and exporting the instruments (docs/PLUGIN.md, section Installer):
;   ISCC.exe installer\VibeStrings.iss
; Result: build\installer\VibeStrings-Setup-<version>-Windows-x64.exe
;
; The user chooses at the start: everyone (administrator), or the current user only.
;   everyone     : {autopf} = C:\Program Files, {autocf} = C:\Program Files\Common Files
;   current user : {autopf} = %LOCALAPPDATA%\Programs, {autocf} = %LOCALAPPDATA%\Programs\Common
; The plug-ins go to {autocf}\VST3 and {autocf}\CLAP, where hosts look for them.
; The instruments go to Documents\VibeStrings\Instruments: the public documents for everyone, else those of the user.

#define AppName "VibeStrings"
#define AppPublisher "VibeOrgan"
#define AppURL "https://github.com/pemaceelectro-cmd/vibestrings"
#ifndef BuildDir
  #define BuildDir "..\build\plugin\out"
#endif
#ifndef InstrumentsDir
  #define InstrumentsDir "..\instruments"
#endif
; For the tests: /DPluginRoot=<folder> and /DInstrumentsRoot=<folder> put the plug-ins and the instruments elsewhere.
#ifndef PluginRoot
  #define PluginRoot "{autocf}"
#endif
; In the documents: seen in the file dialogs, and anyone can add their own exports there. They stay when VibeStrings is removed.
#ifndef InstrumentsRoot
  #define InstrumentsRoot "{autodocs}\VibeStrings\Instruments"
#endif
; That of cpp/iplug2/config.h, which the application carries.
#define AppVersion GetStringFileInfo(AddBackslash(SourcePath) + BuildDir + "\VibeStrings.exe", "ProductVersion")
#if AppVersion == ""
  #error VibeStrings.exe is missing or has no version: build the plug-in first
#endif

[Setup]
; Never to be changed: a new version replaces the old one thanks to it.
AppId={{7D0B3C52-5E0F-4B6B-9C1D-2F6A8E94B317}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
OutputDir=..\build\installer
OutputBaseFilename={#AppName}-Setup-{#AppVersion}-Windows-x64
SetupIconFile=..\cpp\iplug2\resources\VibeStrings.ico
UninstallDisplayIcon={app}\VibeStrings.ico
UninstallDisplayName={#AppName} {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=yes
VersionInfoVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoProductName={#AppName}

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
french.TypeFull=Installation complète
english.TypeFull=Full installation
french.TypeCustom=Installation personnalisée
english.TypeCustom=Custom installation
french.CompInstruments=Instruments (.vsinst)
english.CompInstruments=Instruments (.vsinst)
french.CompStandalone=Application autonome
english.CompStandalone=Standalone application
french.CompVst3=Plug-in VST3
english.CompVst3=VST3 plug-in
french.CompClap=Plug-in CLAP
english.CompClap=CLAP plug-in

[Types]
Name: "full"; Description: "{cm:TypeFull}"
Name: "custom"; Description: "{cm:TypeCustom}"; Flags: iscustom

[Components]
; Nothing plays without the instruments: they are always installed.
Name: "instruments"; Description: "{cm:CompInstruments}"; Types: full custom; Flags: fixed
Name: "standalone"; Description: "{cm:CompStandalone}"; Types: full custom
Name: "vst3"; Description: "{cm:CompVst3}"; Types: full custom
Name: "clap"; Description: "{cm:CompClap}"; Types: full custom

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Components: standalone; Flags: unchecked

[Dirs]
; Read only: Explorer then shows the icon that desktop.ini names.
Name: "{#PluginRoot}\VST3\VibeStrings.vst3"; Attribs: readonly; Components: vst3

[Files]
Source: "{#InstrumentsDir}\*.vsinst"; DestDir: "{#InstrumentsRoot}"; Components: instruments; Flags: ignoreversion
Source: "{#BuildDir}\VibeStrings.exe"; DestDir: "{app}"; Components: standalone; Flags: ignoreversion
Source: "{#BuildDir}\VibeStrings.vst3\Contents\*"; DestDir: "{#PluginRoot}\VST3\VibeStrings.vst3\Contents"; Components: vst3; Flags: ignoreversion overwritereadonly recursesubdirs createallsubdirs
Source: "{#BuildDir}\VibeStrings.vst3\PlugIn.ico"; DestDir: "{#PluginRoot}\VST3\VibeStrings.vst3"; Components: vst3; Flags: ignoreversion overwritereadonly uninsremovereadonly
Source: "{#BuildDir}\VibeStrings.vst3\desktop.ini"; DestDir: "{#PluginRoot}\VST3\VibeStrings.vst3"; Attribs: hidden system; Components: vst3; Flags: ignoreversion overwritereadonly uninsremovereadonly
Source: "{#BuildDir}\VibeStrings.clap"; DestDir: "{#PluginRoot}\CLAP"; Components: clap; Flags: ignoreversion
Source: "..\cpp\iplug2\resources\VibeStrings.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "licenses\*.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Registry]
; Where the plug-ins and the application look for the instruments (Installed in cpp/iplug2/VibeStrings.cpp).
Root: HKA; Subkey: "Software\{#AppName}"; ValueType: string; ValueName: "InstrumentsDir"; ValueData: "{#InstrumentsRoot}"; Flags: uninsdeletevalue uninsdeletekeyifempty

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\VibeStrings.exe"; Components: standalone
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\VibeStrings.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\VibeStrings.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Components: standalone; Flags: nowait postinstall skipifsilent unchecked
