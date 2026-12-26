#define NomeApp "LocBox"
#define NomeDiPrima "Local AI Frame Classifier"
#define IdApp "LorenzoDainelli.LocBox"

#ifndef Versione
  #define Versione "2.0.0-sviluppo"
#endif
#ifndef VersioneNumerica
  #define VersioneNumerica "2.0.0.0"
#endif
#ifndef Sorgente
  #define Sorgente "..\costruzione"
#endif
#ifndef Uscita
  #define Uscita "..\uscita"
#endif

[Setup]
AppId={{8B1F4C2E-6D3A-4E1B-9A57-2C0D5E7F9A11}
AppName={#NomeApp}
AppVersion={#Versione}
AppVerName={#NomeApp} {#Versione}
AppPublisher=Lorenzo Dainelli
AppComments=Le tue foto, sul tuo computer
VersionInfoVersion={#VersioneNumerica}
VersionInfoProductName={#NomeApp}
VersionInfoDescription=Installazione di {#NomeApp}
DefaultDirName={autopf}\{#NomeApp}
UsePreviousAppDir=no
UsePreviousGroup=no
DefaultGroupName={#NomeApp}
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Uscita}
OutputBaseFilename=LocBox-{#Versione}
SetupIconFile=..\officina\web\statici\officina.ico
UninstallDisplayIcon={app}\app\officina\web\statici\officina.ico
UninstallDisplayName={#NomeApp}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
AppMutex=LocalAIFrameClassifier-una-sola
CloseApplications=force
RestartApplications=no
ShowLanguageDialog=no
LanguageDetectionMethod=none

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktop"; Description: "Metti un'icona sul desktop"

[Files]
Source: "{#Sorgente}\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Sorgente}\app\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Sorgente}\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: ServeWebView2
Source: "aggiornamento\officina-serif.ttf"; Flags: dontcopy
Source: "aggiornamento\OFL.txt"; Flags: dontcopy

[InstallDelete]
Type: files; Name: "{autoprograms}\{#NomeDiPrima}.lnk"
Type: files; Name: "{autoprograms}\Officina prova.lnk"
Type: files; Name: "{autodesktop}\{#NomeDiPrima}.lnk"

[Icons]
Name: "{autoprograms}\{#NomeApp}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m officina.programma"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\officina\web\statici\officina.ico"; Comment: "Le tue foto, sul tuo computer"; AppUserModelID: "{#IdApp}"
Name: "{autodesktop}\{#NomeApp}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m officina.programma"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\officina\web\statici\officina.ico"; Comment: "Le tue foto, sul tuo computer"; AppUserModelID: "{#IdApp}"; Tasks: desktop
Name: "{autoprograms}\LocBox prova"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m officina.programma.officina_prova"; WorkingDir: "{app}\app"; IconFilename: "{app}\app\officina\web\statici\officina.ico"; Comment: "Il programma con foto e video pubblici, separato dal tuo archivio"; AppUserModelID: "{#IdApp}.Prova"

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Preparo la finestra del programma..."; Flags: waituntilterminated; Check: ServeWebView2
Filename: "{app}\python\pythonw.exe"; Parameters: "-m officina.programma"; WorkingDir: "{app}\app"; Description: "Apri {#NomeApp}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\python\pythonw.exe"; Parameters: "-m officina.programma"; WorkingDir: "{app}\app"; Flags: nowait; Check: VuoleRiaprire

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\app.vecchia"
Type: filesandordirs; Name: "{app}\python.vecchia"

[Code]
const
  ChiaveWebView2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function VersioneValida(Valore: String): Boolean;
begin
  Result := (Valore <> '') and (Valore <> '0.0.0.0');
end;

function WebView2Presente: Boolean;
var
  Valore: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\' + ChiaveWebView2, 'pv', Valore) then
    Result := VersioneValida(Valore);
  if (not Result) and RegQueryStringValue(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + ChiaveWebView2, 'pv', Valore) then
    Result := VersioneValida(Valore);
  if (not Result) and RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\' + ChiaveWebView2, 'pv', Valore) then
    Result := VersioneValida(Valore);
end;

function ServeWebView2: Boolean;
begin
  Result := not WebView2Presente;
end;

function VuoleRiaprire: Boolean;
begin
  Result := ExpandConstant('{param:RIAPRI|0}') = '1';
end;

var
  Finito: Boolean;
  Spostati: Boolean;

function CasaDiPrima: String;
begin
  Result := ExpandConstant('{autopf}\{#NomeDiPrima}');
end;

procedure FermaChiStaIn(Cartella: String);
var
  Codice: Integer;
begin
  Exec('powershell.exe', '-NoProfile -NonInteractive -WindowStyle Hidden -Command "$d=''' + Cartella + '\''; Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force -ErrorAction SilentlyContinue"', '', SW_HIDE, ewWaitUntilTerminated, Codice);
end;

procedure FermaIlProgramma;
begin
  FermaChiStaIn(ExpandConstant('{app}'));
  if DirExists(CasaDiPrima) then
    FermaChiStaIn(CasaDiPrima);
end;

procedure TogliLaCasaDiPrima;
var
  Casa: String;
begin
  Casa := CasaDiPrima;
  if not DirExists(Casa) then
    Exit;
  DelTree(Casa + '\app', True, True, True);
  DelTree(Casa + '\python', True, True, True);
  DelTree(Casa + '\app.vecchia', True, True, True);
  DelTree(Casa + '\python.vecchia', True, True, True);
  DelTree(Casa + '\unins000.*', False, True, False);
  RemoveDir(Casa);
end;

procedure AggiustaLeIcone(Guscio: Variant; Dove: String);
var
  Trovato: TFindRec;
  Icona: Variant;
  Vecchia, Nuova, Verso, Apre, Prima: String;
begin
  Prima := Lowercase(CasaDiPrima + '\');
  if not FindFirst(Dove + '\*.lnk', Trovato) then
    Exit;
  try
    repeat
      Vecchia := Dove + '\' + Trovato.Name;
      try
        Icona := Guscio.CreateShortcut(Vecchia);
        Verso := Icona.TargetPath;
        Apre := Icona.Arguments;
        if Pos(Prima, Lowercase(Verso)) = 1 then
        begin
          Nuova := ExpandConstant('{autoprograms}\{#NomeApp}.lnk');
          if Pos('officina_prova', Apre) > 0 then
            Nuova := ExpandConstant('{autoprograms}\{#NomeApp} prova.lnk');
          if FileCopy(Nuova, Vecchia, False) then
            Log('Icona aggiustata: ' + Vecchia)
          else
            Log('Icona non aggiustata: ' + Vecchia);
        end;
      except
        Log('Icona saltata: ' + GetExceptionMessage);
      end;
    until not FindNext(Trovato);
  finally
    FindClose(Trovato);
  end;
end;

procedure AggiustaLeIconeBloccate;
var
  Guscio: Variant;
  Veloci: String;
begin
  try
    Guscio := CreateOleObject('WScript.Shell');
    Veloci := ExpandConstant('{userappdata}\Microsoft\Internet Explorer\Quick Launch');
    AggiustaLeIcone(Guscio, Veloci);
    AggiustaLeIcone(Guscio, Veloci + '\User Pinned\TaskBar');
    AggiustaLeIcone(Guscio, Veloci + '\User Pinned\StartMenu');
    AggiustaLeIcone(Guscio, ExpandConstant('{autodesktop}'));
    AggiustaLeIcone(Guscio, ExpandConstant('{autoprograms}'));
  except
    Log('Icone non controllate: ' + GetExceptionMessage);
  end;
end;

function Sposta(Da, A: String): Boolean;
var
  Prova: Integer;
begin
  Result := True;
  if not DirExists(Da) then
    Exit;
  if DirExists(A) then
    DelTree(A, True, True, True);
  for Prova := 1 to 20 do
  begin
    if RenameFile(Da, A) then
      Exit;
    if (Prova mod 5) = 0 then
      FermaIlProgramma;
    Sleep(500);
  end;
  Result := False;
end;

procedure Rimetti(Parte: String);
begin
  if DirExists(ExpandConstant('{app}\' + Parte + '.vecchia')) then
  begin
    DelTree(ExpandConstant('{app}\' + Parte), True, True, True);
    RenameFile(ExpandConstant('{app}\' + Parte + '.vecchia'), ExpandConstant('{app}\' + Parte));
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  SetCurrentDir(ExpandConstant('{tmp}'));
  if (not DirExists(ExpandConstant('{app}'))) and (not DirExists(CasaDiPrima)) then
    Exit;
  FermaIlProgramma;
  Sleep(1000);
  if not DirExists(ExpandConstant('{app}')) then
    Exit;
  Spostati := True;
  if Sposta(ExpandConstant('{app}\app'), ExpandConstant('{app}\app.vecchia')) then
  begin
    if Sposta(ExpandConstant('{app}\python'), ExpandConstant('{app}\python.vecchia')) then
      Exit;
    Rimetti('app');
  end;
  Result := 'Il programma non si lascia chiudere. Riavvia il computer e apri di nuovo questa installazione: le tue foto e il tuo archivio non sono stati toccati.';
end;

const
  SoloPerQuesto = $10;
  AngoliTondi = 33;
  Largo = 520;
  Alto = 340;
  Colonna = 300;
  Pallino = 26;

var
  Vestita: Boolean;
  Colori: array[0..6] of TColor;
  Cornice: TPanel;
  Titolo, Sotto, Marchio, Percento: TNewStaticText;
  Pallini: array[0..2] of TBitmapImage;
  Voci: array[0..2] of TNewStaticText;
  Barra: TBitmapImage;
  Passo, Respiro, Quota: Integer;
  Orologio: LongWord;
  CaratterePronto: String;

function AddFontResourceEx(Nome: String; Modi: DWORD; Riservato: Cardinal): Integer;
  external 'AddFontResourceExW@gdi32.dll stdcall';
function RemoveFontResourceEx(Nome: String; Modi: DWORD; Riservato: Cardinal): BOOL;
  external 'RemoveFontResourceExW@gdi32.dll stdcall';
function DwmSetWindowAttribute(Finestra: HWND; Attributo: DWORD; var Valore: DWORD; Misura: DWORD): Integer;
  external 'DwmSetWindowAttribute@dwmapi.dll stdcall delayload';
function GetSystemMetrics(Indice: Integer): Integer;
  external 'GetSystemMetrics@user32.dll stdcall';
function SetTimer(Finestra: HWND; Evento, Ogni: LongWord; Chiamata: LongWord): LongWord;
  external 'SetTimer@user32.dll stdcall';
function KillTimer(Finestra: HWND; Evento: LongWord): BOOL;
  external 'KillTimer@user32.dll stdcall';

function ColoreDa(Testo: String; var Colore: TColor): Boolean;
var
  Valore: Integer;
begin
  Result := False;
  if Length(Testo) <> 6 then
    Exit;
  Valore := StrToIntDef('$' + Testo, -1);
  if Valore < 0 then
    Exit;
  Colore := ((Valore and $FF) shl 16) or (Valore and $FF00) or ((Valore shr 16) and $FF);
  Result := True;
end;

function LeggiColori: Boolean;
var
  Testo: String;
  I, Virgola: Integer;
begin
  Result := False;
  Testo := ExpandConstant('{param:COLORI|}');
  for I := 0 to 6 do
  begin
    Virgola := Pos(',', Testo);
    if Virgola = 0 then
      Virgola := Length(Testo) + 1;
    if not ColoreDa(Copy(Testo, 1, Virgola - 1), Colori[I]) then
      Exit;
    Delete(Testo, 1, Virgola);
  end;
  Result := Testo = '';
end;

function Mescola(Sopra, Fondo: TColor; Parte: Integer): TColor;
var
  R, G, B: Integer;
begin
  R := ((Sopra and $FF) * Parte + (Fondo and $FF) * (100 - Parte)) div 100;
  G := (((Sopra shr 8) and $FF) * Parte + ((Fondo shr 8) and $FF) * (100 - Parte)) div 100;
  B := (((Sopra shr 16) and $FF) * Parte + ((Fondo shr 16) and $FF) * (100 - Parte)) div 100;
  Result := R or (G shl 8) or (B shl 16);
end;

function NomeDellaVersione: String;
var
  Versione: String;
  Dove: Integer;
begin
  Versione := ExpandConstant('{param:VERSIONE|}');
  Dove := Pos('-beta.', Versione);
  if Versione = '' then
    Result := 'Aggiorno il programma'
  else if Dove > 0 then
    Result := 'Aggiorno alla beta ' + Copy(Versione, Dove + 6, Length(Versione))
  else
    Result := 'Aggiorno alla versione ' + Versione;
end;

function Scritta(Padre: TWinControl; Testo, Carattere: String; Pixel: Integer; Colore: TColor): TNewStaticText;
begin
  Result := TNewStaticText.Create(WizardForm);
  Result.Parent := Padre;
  Result.AutoSize := True;
  Result.Font.Name := Carattere;
  Result.Font.Height := -ScaleY(Pixel);
  Result.Font.Color := Colore;
  Result.Caption := Testo;
end;

procedure DisegnaPallino(I: Integer);
var
  Tela: TCanvas;
  L, M, Alone: Integer;
begin
  L := Pallini[I].Width;
  M := ScaleX(3);
  Pallini[I].Bitmap.Width := L;
  Pallini[I].Bitmap.Height := L;
  Tela := Pallini[I].Bitmap.Canvas;
  Tela.Pen.Width := 1;
  Tela.Brush.Color := Colori[0];
  Tela.Pen.Color := Colori[0];
  Tela.Rectangle(0, 0, L, L);
  if I < Passo then
  begin
    Tela.Brush.Color := Colori[5];
    Tela.Pen.Color := Colori[5];
    Tela.Ellipse(M, M, L - M, L - M);
    Tela.Pen.Color := Colori[6];
    Tela.Pen.Width := ScaleX(2);
    Tela.MoveTo(L * 9 div 26, L * 13 div 26);
    Tela.LineTo(L * 12 div 26, L * 16 div 26);
    Tela.LineTo(L * 17 div 26, L * 10 div 26);
  end
  else if I = Passo then
  begin
    Alone := Respiro;
    if Alone > 10 then
      Alone := 20 - Alone;
    Tela.Brush.Color := Mescola(Colori[5], Colori[0], 8 + Alone * 2);
    Tela.Pen.Color := Tela.Brush.Color;
    Tela.Ellipse(0, 0, L, L);
    Tela.Brush.Color := Colori[0];
    Tela.Pen.Color := Colori[5];
    Tela.Ellipse(M, M, L - M, L - M);
  end
  else
  begin
    Tela.Brush.Color := Colori[0];
    Tela.Pen.Color := Colori[2];
    Tela.Ellipse(M, M, L - M, L - M);
  end;
  Pallini[I].Invalidate;
end;

procedure DisegnaBarra;
var
  Tela: TCanvas;
  Fatto: Integer;
begin
  Barra.Bitmap.Width := Barra.Width;
  Barra.Bitmap.Height := Barra.Height;
  Tela := Barra.Bitmap.Canvas;
  Tela.Pen.Width := 1;
  Tela.Brush.Color := Colori[1];
  Tela.Pen.Color := Colori[1];
  Tela.Rectangle(0, 0, Barra.Width, Barra.Height);
  Fatto := Barra.Width * Quota div 100;
  if Fatto > 0 then
  begin
    Tela.Brush.Color := Colori[5];
    Tela.Pen.Color := Colori[5];
    Tela.Rectangle(0, 0, Fatto, Barra.Height);
  end;
  Barra.Invalidate;
  Percento.Caption := IntToStr(Quota) + '%';
  Percento.Left := Barra.Left + Barra.Width - Percento.Width;
end;

procedure MostraIlPasso(Nuovo: Integer);
var
  I: Integer;
begin
  if not Vestita then
    Exit;
  Passo := Nuovo;
  Respiro := 0;
  for I := 0 to 2 do
  begin
    if I <= Passo then
      Voci[I].Font.Color := Colori[3]
    else
      Voci[I].Font.Color := Colori[4];
    DisegnaPallino(I);
  end;
end;

procedure Respira(Finestra: HWND; Messaggio: LongWord; Evento: LongWord; Tempo: LongWord);
begin
  if Vestita and (Passo >= 0) and (Passo <= 2) then
  begin
    Respiro := (Respiro + 1) mod 20;
    DisegnaPallino(Passo);
  end;
end;

procedure VestiLaFinestra;
var
  I, Su, Sinistra: Integer;
  Carattere: String;
begin
  Carattere := 'Georgia';
  try
    ExtractTemporaryFile('officina-serif.ttf');
    CaratterePronto := ExpandConstant('{tmp}\officina-serif.ttf');
    if AddFontResourceEx(CaratterePronto, SoloPerQuesto, 0) > 0 then
      Carattere := 'Officina Serif'
    else
      CaratterePronto := '';
  except
    CaratterePronto := '';
  end;

  Log('Finestra: carattere ' + Carattere);
  WizardForm.BorderStyle := bsNone;
  WizardForm.Caption := 'Aggiorno {#NomeApp}';
  WizardForm.ClientWidth := ScaleX(Largo);
  WizardForm.ClientHeight := ScaleY(Alto);
  WizardForm.Left := (GetSystemMetrics(0) - WizardForm.Width) div 2;
  WizardForm.Top := (GetSystemMetrics(1) - WizardForm.Height) div 2;
  WizardForm.Color := Colori[2];

  Log('Finestra: misure fatte');
  Cornice := TPanel.Create(WizardForm);
  Cornice.Parent := WizardForm;
  Cornice.BevelOuter := bvNone;
  Cornice.ParentBackground := False;
  Cornice.Color := Colori[0];
  Cornice.SetBounds(1, 1, WizardForm.ClientWidth - 2, WizardForm.ClientHeight - 2);
  Cornice.BringToFront;

  Marchio := Scritta(Cornice, '{#NomeApp}', Carattere, 15, Colori[3]);
  Marchio.Left := ScaleX(24);
  Marchio.Top := ScaleY(20);

  Titolo := Scritta(Cornice, NomeDellaVersione, Carattere, 26, Colori[3]);
  Sotto := Scritta(Cornice, 'Il programma si riapre da solo alla fine.', 'Segoe UI', 14, Colori[4]);

  Su := ScaleY(76);
  Titolo.Top := Su;
  Titolo.Left := (Cornice.Width - Titolo.Width) div 2;
  Su := Su + Titolo.Height + ScaleY(8);
  Sotto.Top := Su;
  Sotto.Left := (Cornice.Width - Sotto.Width) div 2;
  Su := Su + Sotto.Height + ScaleY(24);

  Log('Finestra: scritte fatte');
  Sinistra := (Cornice.Width - ScaleX(Colonna)) div 2;
  for I := 0 to 2 do
  begin
    Pallini[I] := TBitmapImage.Create(WizardForm);
    Pallini[I].Parent := Cornice;
    Pallini[I].SetBounds(Sinistra - ScaleX(3), Su, ScaleX(Pallino), ScaleX(Pallino));
    Voci[I] := Scritta(Cornice, '', 'Segoe UI', 14, Colori[4]);
    Voci[I].Left := Sinistra + ScaleX(30);
    Su := Su + ScaleX(Pallino) + ScaleY(4);
  end;
  Voci[0].Caption := 'Chiudo il programma';
  Voci[1].Caption := 'Metto i file nuovi';
  Voci[2].Caption := 'Riapro il programma';
  for I := 0 to 2 do
    Voci[I].Top := Pallini[I].Top + (Pallini[I].Height - Voci[I].Height) div 2;

  Su := Su + ScaleY(16);
  Barra := TBitmapImage.Create(WizardForm);
  Barra.Parent := Cornice;
  Barra.SetBounds(Sinistra, Su, ScaleX(Colonna), ScaleY(3));
  Percento := Scritta(Cornice, '0%', 'Segoe UI', 12, Colori[4]);
  Percento.Top := Su + ScaleY(10);

  Log('Finestra: passi fatti');
  Vestita := True;
  Quota := 0;
  DisegnaBarra;
  MostraIlPasso(0);
end;

procedure InitializeWizard;
begin
  Passo := -1;
  if WizardSilent and LeggiColori then
  try
    VestiLaFinestra;
    Log('Finestra vestita.');
  except
    Log('Finestra non vestita: ' + GetExceptionMessage);
    Vestita := False;
    if Cornice <> nil then
      Cornice.Visible := False;
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Valore: DWORD;
begin
  if not Vestita then
    Exit;
  Cornice.BringToFront;
  if Orologio = 0 then
  begin
    Valore := 2;
    try
      DwmSetWindowAttribute(WizardForm.Handle, AngoliTondi, Valore, 4);
    except
    end;
    Orologio := SetTimer(WizardForm.Handle, 7, 80, CreateCallback(@Respira));
  end;
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Nuova: Integer;
begin
  if (not Vestita) or (MaxProgress <= 0) then
    Exit;
  Nuova := Round(CurProgress / MaxProgress * 100);
  if Nuova > 100 then
    Nuova := 100;
  if Nuova <> Quota then
  begin
    Quota := Nuova;
    DisegnaBarra;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    MostraIlPasso(1);
  if CurStep = ssPostInstall then
  begin
    Finito := True;
    DelTree(ExpandConstant('{app}\app.vecchia'), True, True, True);
    DelTree(ExpandConstant('{app}\python.vecchia'), True, True, True);
    TogliLaCasaDiPrima;
    AggiustaLeIconeBloccate;
    if Vestita then
    begin
      Quota := 100;
      DisegnaBarra;
      MostraIlPasso(2);
    end;
  end;
end;

procedure DeinitializeSetup;
begin
  if Orologio <> 0 then
    KillTimer(WizardForm.Handle, 7);
  if CaratterePronto <> '' then
    RemoveFontResourceEx(CaratterePronto, SoloPerQuesto, 0);
  if Spostati and not Finito then
  begin
    Rimetti('app');
    Rimetti('python');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Cartella: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Cartella := ExpandConstant('{localappdata}\{#NomeApp}\librerie');
    if DirExists(Cartella) and (not UninstallSilent) then
      if MsgBox('Vuoi togliere anche i motori scaricati al primo avvio? Occupano qualche GB.' + #13#10#13#10 + 'Il tuo archivio e le tue foto non si toccano.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Cartella, True, True, True);
  end;
end;
