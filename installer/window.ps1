<#
Local Audio TTS: the installer's window. It starts engine.ps1 hidden and shows its events as a
checklist. Install.bat opens it.

For tests and screenshots: -Replay shows a file of events instead of installing, -Snapshots saves
pictures of the window in a folder, and -Start presses the button by itself.
#>
param(
    [ValidateSet('', 'es', 'en')][string]$Lang = '',
    [string]$Replay = '',
    [string]$Snapshots = '',
    [switch]$Start,
    [switch]$NoShortcut,
    [switch]$NoLaunch
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Engine = Join-Path $PSScriptRoot 'engine.ps1'

try {
    Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
} catch {
    # No windows on this system: the same checklist as text.
    Start-Process powershell -ArgumentList '-NoProfile', '-NoExit', '-ExecutionPolicy', 'Bypass', '-File', "`"$Engine`""
    exit
}

[xml]$Xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Local Audio TTS" Width="940" SizeToContent="Height" ResizeMode="CanMinimize"
        WindowStartupLocation="CenterScreen" Background="#0F1411" Foreground="#EDF0EA"
        FontFamily="Segoe UI" FontSize="13.5" UseLayoutRounding="True" TextOptions.TextFormattingMode="Display">
  <Window.Resources>
    <Style x:Key="Base" TargetType="Button">
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Padding" Value="16,9"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="Edge" CornerRadius="10" Background="{TemplateBinding Background}"
                    BorderBrush="{TemplateBinding BorderBrush}" BorderThickness="{TemplateBinding BorderThickness}"
                    Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="Edge" Property="Opacity" Value="0.88"/></Trigger>
              <Trigger Property="IsKeyboardFocused" Value="True"><Setter TargetName="Edge" Property="BorderBrush" Value="#FFFFFF"/></Trigger>
              <Trigger Property="IsEnabled" Value="False"><Setter TargetName="Edge" Property="Opacity" Value="0.45"/></Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
    <Style x:Key="Primary" TargetType="Button" BasedOn="{StaticResource Base}">
      <Setter Property="Background" Value="#C4FA77"/>
      <Setter Property="BorderBrush" Value="#C4FA77"/>
      <Setter Property="Foreground" Value="#16210F"/>
    </Style>
    <Style x:Key="Quiet" TargetType="Button" BasedOn="{StaticResource Base}">
      <Setter Property="Background" Value="#212B25"/>
      <Setter Property="BorderBrush" Value="#3B4840"/>
      <Setter Property="Foreground" Value="#EDF0EA"/>
    </Style>
    <Style x:Key="Card" TargetType="Border">
      <Setter Property="Background" Value="#18201B"/>
      <Setter Property="BorderBrush" Value="#2F3A33"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="CornerRadius" Value="16"/>
      <Setter Property="Padding" Value="20,16"/>
    </Style>
  </Window.Resources>
  <Grid x:Name="Page" Background="#0F1411">
  <Grid Margin="26,22">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>

    <DockPanel Margin="2,0,2,18">
      <StackPanel DockPanel.Dock="Right" Orientation="Horizontal" VerticalAlignment="Center">
        <Button x:Name="Es" Content="ES" Style="{StaticResource Quiet}" Padding="11,6" Margin="0,0,6,0"/>
        <Button x:Name="En" Content="EN" Style="{StaticResource Quiet}" Padding="11,6"/>
      </StackPanel>
      <Border Width="46" Height="46" CornerRadius="13" Background="#1B2B22" BorderBrush="#34483C" BorderThickness="1">
        <Path Data="M8,14 V18 M12,10.5 V21.5 M16,7 V25 M20,11.5 V20.5 M24,14.5 V17.5" Stroke="#C4FA77" StrokeThickness="2.6"
              StrokeStartLineCap="Round" StrokeEndLineCap="Round" Stretch="Uniform" Margin="11"/>
      </Border>
      <StackPanel Margin="14,0,0,0" VerticalAlignment="Center">
        <TextBlock x:Name="Heading" FontSize="22" FontWeight="Bold"/>
        <TextBlock x:Name="Subtitle" Foreground="#A8B2AA"/>
      </StackPanel>
    </DockPanel>

    <Grid Grid.Row="1">
      <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="16"/><ColumnDefinition/></Grid.ColumnDefinitions>
      <Border Style="{StaticResource Card}"><StackPanel x:Name="Left"/></Border>
      <Grid Grid.Column="2">
        <Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="16"/><RowDefinition/></Grid.RowDefinitions>
        <Border Style="{StaticResource Card}"><StackPanel x:Name="Right"/></Border>
        <Border x:Name="Note" Grid.Row="2" Style="{StaticResource Card}" Background="#1B2B22" BorderBrush="#34483C" MinHeight="206">
          <DockPanel LastChildFill="True">
            <WrapPanel x:Name="Actions" DockPanel.Dock="Bottom" Margin="0,12,0,0" Visibility="Collapsed">
              <Button x:Name="OpenPage" Style="{StaticResource Primary}" Margin="0,0,8,0"/>
              <Button x:Name="CopyCode" Style="{StaticResource Quiet}"/>
            </WrapPanel>
            <StackPanel>
              <TextBlock x:Name="NoteTitle" FontSize="17" FontWeight="Bold" TextWrapping="Wrap"/>
              <TextBlock x:Name="NoteText" Foreground="#DADFDD" TextWrapping="Wrap" Margin="0,6,0,0" LineHeight="19.5"/>
              <Border x:Name="CodeBox" Background="#0F1411" BorderBrush="#C4FA77" BorderThickness="1" CornerRadius="10"
                      Padding="16,6" Margin="0,12,0,0" HorizontalAlignment="Left" Visibility="Collapsed">
                <TextBlock x:Name="Code" FontFamily="Consolas" FontSize="25" FontWeight="Bold" Foreground="#C4FA77"/>
              </Border>
            </StackPanel>
          </DockPanel>
        </Border>
      </Grid>
    </Grid>

    <Grid Grid.Row="2" Margin="2,18,2,0">
      <Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition Width="Auto"/><ColumnDefinition Width="Auto"/></Grid.ColumnDefinitions>
      <StackPanel VerticalAlignment="Center" Margin="0,0,24,0">
        <Border Height="8" CornerRadius="4" Background="#2A3B31">
          <Border x:Name="Bar" HorizontalAlignment="Left" Width="0" CornerRadius="4" Background="#C4FA77"/>
        </Border>
        <DockPanel Margin="0,8,0,0">
          <TextBlock x:Name="Credit" DockPanel.Dock="Right" Foreground="#A8B2AA" Cursor="Hand"/>
          <TextBlock x:Name="Count" Foreground="#A8B2AA"/>
        </DockPanel>
      </StackPanel>
      <Button x:Name="Details" Grid.Column="1" Style="{StaticResource Quiet}" Margin="0,0,8,0" Visibility="Collapsed"/>
      <Button x:Name="Main" Grid.Column="2" Style="{StaticResource Primary}" MinWidth="150" FontSize="15" Padding="22,12" IsDefault="True"/>
    </Grid>
  </Grid>
  </Grid>
</Window>
'@
$Window = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $Xaml))
$Ui = @{}
foreach ($name in 'Page', 'Es', 'En', 'Heading', 'Subtitle', 'Left', 'Right', 'Note', 'NoteTitle', 'NoteText', 'CodeBox', 'Code',
    'Actions', 'OpenPage', 'CopyCode', 'Bar', 'Count', 'Credit', 'Details', 'Main') { $Ui[$name] = $Window.FindName($name) }
$icon = Join-Path $PSScriptRoot 'icon.ico'
if (Test-Path $icon) { $Window.Icon = [Windows.Media.Imaging.BitmapFrame]::Create([Uri]$icon) }

$AllTexts = Get-Content (Join-Path $PSScriptRoot 'strings.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$Groups = @(
    @{ side = 'Left'; name = 'groupPc'; steps = 'windows', 'cpu', 'memory', 'disk' }
    @{ side = 'Left'; name = 'groupInstall'; steps = 'tools', 'python', 'packages', 'account', 'models' }
    @{ side = 'Right'; name = 'groupTest'; steps = 'voices', 'cloning', 'app' }
    @{ side = 'Right'; name = 'groupDone'; steps = , 'shortcut' }
)
$Steps = $Groups | ForEach-Object { $_.steps }
$S = @{
    lang = if ($Lang) { $Lang } elseif ((Get-UICulture).Name -like 'es*') { 'es' } else { 'en' }
    mode = 'intro'; process = $null; events = ''; read = 0; log = Join-Path $Root '.tools\install.log'
    status = @{}; action = $null; opened = @(); shots = 0
}

function Get-Brush([string]$Color) { (New-Object Windows.Media.BrushConverter).ConvertFromString($Color) }

function Get-Text([string]$Key, [object[]]$Values = @()) {
    $text = $AllTexts.($S.lang).$Key
    if ($text) { $text -f @($Values + @('', '', '')) } else { '' }
}

# The checklist

$Rows = @{}; $Titles = @{}
$Shapes = @{ ok = 'M6.5,11.5 L9.8,14.8 L15.8,7.8'; fail = 'M7.5,7.5 L14.5,14.5 M14.5,7.5 L7.5,14.5'; warn = 'M11,6 V12 M11,15.4 V15.5' }

foreach ($group in $Groups) {
    $title = New-Object Windows.Controls.TextBlock
    $title.FontSize = 12.5; $title.FontWeight = 'SemiBold'; $title.Foreground = Get-Brush '#C4FA77'
    $title.Margin = if ($Ui[$group.side].Children.Count) { '0,12,0,4' } else { '0,0,0,4' }
    [void]$Ui[$group.side].Children.Add($title)
    $Titles[$group.name] = $title
    foreach ($step in $group.steps) {
        $row = New-Object Windows.Controls.DockPanel
        $row.Margin = '0,4'
        $sign = New-Object Windows.Controls.Grid
        $sign.Width = 22; $sign.Height = 22; $sign.Margin = '0,1,12,0'; $sign.VerticalAlignment = 'Top'
        $disc = New-Object Windows.Shapes.Ellipse
        $disc.StrokeThickness = 1.8
        $mark = New-Object Windows.Shapes.Path
        $mark.StrokeThickness = 2.4; $mark.StrokeStartLineCap = 'Round'; $mark.StrokeEndLineCap = 'Round'; $mark.StrokeLineJoin = 'Round'
        $spin = New-Object Windows.Shapes.Path
        $spin.Data = [Windows.Media.Geometry]::Parse('M11,1.5 A9.5,9.5 0 0 1 20.5,11'); $spin.Stroke = Get-Brush '#C4FA77'
        $spin.StrokeThickness = 2.4; $spin.StrokeStartLineCap = 'Round'; $spin.StrokeEndLineCap = 'Round'
        $spin.RenderTransform = New-Object Windows.Media.RotateTransform 0, 11, 11
        [void]$sign.Children.Add($disc); [void]$sign.Children.Add($mark); [void]$sign.Children.Add($spin)
        $words = New-Object Windows.Controls.StackPanel
        $name = New-Object Windows.Controls.TextBlock
        $name.FontWeight = 'SemiBold'
        $detail = New-Object Windows.Controls.TextBlock
        $detail.FontSize = 12.5; $detail.TextWrapping = 'Wrap'
        [void]$words.Children.Add($name); [void]$words.Children.Add($detail)
        [void]$row.Children.Add($sign); [void]$row.Children.Add($words)
        [void]$Ui[$group.side].Children.Add($row)
        $Rows[$step] = @{ name = $name; detail = $detail; disc = $disc; mark = $mark; spin = $spin; state = '' }
    }
}

function Show-Row([string]$Step) {
    $row = $Rows[$Step]; $now = $S.status[$Step]
    $state = if ($now) { $now.state } else { 'pending' }
    $row.name.Text = Get-Text $Step
    $row.detail.Text = if ($now) { Get-Text $now.key $now.values } else { Get-Text 'pending' }
    if ($row.state -eq $state) { return }
    $row.state = $state
    $busy = $state -in 'running', 'action'
    $colors = @{ ok = '#C4FA77'; warn = '#F0C060'; fail = '#FF8F7A'; running = '#3B4840'; action = '#3B4840'; pending = '#4A574F' }
    $row.disc.Stroke = Get-Brush $colors[$state]
    $row.disc.Fill = if ($state -in 'ok', 'warn', 'fail') { Get-Brush $colors[$state] } else { Get-Brush 'Transparent' }
    $row.mark.Stroke = Get-Brush '#16210F'
    $row.mark.Data = if ($Shapes[$state]) { [Windows.Media.Geometry]::Parse($Shapes[$state]) } else { $null }
    $row.name.Foreground = Get-Brush $(if ($state -eq 'pending') { '#A8B2AA' } else { '#EDF0EA' })
    $row.detail.Foreground = Get-Brush $(switch ($state) { 'fail' { '#FFA493' } 'warn' { '#F0C060' } 'action' { '#C4FA77' } default { '#A8B2AA' } })
    $row.spin.Visibility = if ($busy) { 'Visible' } else { 'Collapsed' }
    $turn = $null
    if ($busy) {
        $turn = New-Object Windows.Media.Animation.DoubleAnimation 0, 360, (New-Object Windows.Duration ([TimeSpan]::FromSeconds(1.1)))
        $turn.RepeatBehavior = [Windows.Media.Animation.RepeatBehavior]::Forever
    }
    $row.spin.RenderTransform.BeginAnimation([Windows.Media.RotateTransform]::AngleProperty, $turn)
}

function Show-Everything {
    $Ui.Heading.Text = Get-Text 'title'; $Ui.Subtitle.Text = Get-Text 'subtitle'; $Ui.Credit.Text = Get-Text 'credit'
    foreach ($code in 'Es', 'En') {
        $on = $S.lang -eq $code.ToLower()
        $Ui[$code].Background = Get-Brush $(if ($on) { '#C4FA77' } else { '#212B25' })
        $Ui[$code].Foreground = Get-Brush $(if ($on) { '#16210F' } else { '#EDF0EA' })
    }
    foreach ($group in $Groups) { $Titles[$group.name].Text = Get-Text $group.name }
    foreach ($step in $Steps) { Show-Row $step }
    $done = @($Steps | Where-Object { $S.status[$_] -and $S.status[$_].state -in 'ok', 'warn' }).Count
    $share = $done
    foreach ($now in $S.status.Values) { if ($now.state -eq 'running' -and $now.share) { $share += [double]$now.share } }
    $Ui.Bar.Width = [math]::Max(0, $Ui.Bar.Parent.ActualWidth * $share / $Steps.Count)
    $Ui.Count.Text = Get-Text 'progress' @($done, $Steps.Count)

    $mode = if ($S.mode -eq 'running' -and $S.action) { $S.action.kind } else { $S.mode }
    $Ui.NoteTitle.Text = Get-Text "${mode}Title"
    $Ui.NoteText.Text = if ($mode -eq 'done' -and $NoLaunch) { Get-Text 'doneQuiet' } else { Get-Text "${mode}Text" }
    $Ui.CodeBox.Visibility = $Ui.CopyCode.Visibility = if ($mode -eq 'code') { 'Visible' } else { 'Collapsed' }
    $Ui.Actions.Visibility = if ($mode -in 'code', 'terms') { 'Visible' } else { 'Collapsed' }
    if ($mode -eq 'code') { $Ui.Code.Text = $S.action.code }
    $Ui.OpenPage.Content = Get-Text 'openPage'; $Ui.CopyCode.Content = Get-Text 'copyCode'; $Ui.Details.Content = Get-Text 'details'
    $Ui.Note.BorderBrush = Get-Brush $(if ($mode -eq 'fail') { '#FF8F7A' } elseif ($mode -in 'code', 'terms', 'done') { '#C4FA77' } else { '#34483C' })
    $Ui.Details.Visibility = if ($mode -eq 'fail' -and (Test-Path $S.log)) { 'Visible' } else { 'Collapsed' }
    $Ui.Main.Content = Get-Text $(switch ($S.mode) { 'intro' { 'install' } 'running' { 'runningTitle' } 'fail' { 'retry' } 'done' { 'open' } })
    $Ui.Main.IsEnabled = $S.mode -ne 'running'
}

# The work

function Open-Page([string]$Address) {
    if ($Address -match '^https://(huggingface\.co|hf\.co|ollerdev\.com)(/|$)' -and -not $Replay) { Start-Process $Address }
}

function Start-Work {
    $S.status = @{}; $S.action = $null; $S.read = 0; $S.mode = 'running'
    if ($Replay) { $S.events = $Replay }
    else {
        $S.events = [IO.Path]::GetTempFileName()
        $arguments = '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$Engine`"", '-Events', "`"$($S.events)`"", '-Lang', $S.lang
        if ($NoShortcut) { $arguments += '-NoShortcut' }
        $S.process = Start-Process powershell -ArgumentList $arguments -WindowStyle Hidden -WorkingDirectory $Root -PassThru
    }
    Show-Everything
    $Timer.Start()
}

function Open-App { Start-Process (Join-Path $Root 'Start Local Audio TTS.bat') -WorkingDirectory $Root }

function Read-Events {
    $ended = $S.process -and $S.process.HasExited  # before reading, so that nothing is missed
    $file = New-Object IO.FileStream $S.events, 'Open', 'Read', 'ReadWrite'
    try {
        [void]$file.Seek($S.read, 'Begin')
        $bytes = New-Object byte[] ($file.Length - $S.read)
        $size = $file.Read($bytes, 0, $bytes.Length)
    } finally { $file.Dispose() }
    $whole = [Array]::LastIndexOf($bytes, [byte]10, [math]::Max(0, $size - 1)) + 1  # complete lines only
    if ($size -and $whole) {
        $S.read += $whole
        foreach ($line in [Text.Encoding]::UTF8.GetString($bytes, 0, $whole).Split("`n")) {
            if (-not $line.Trim()) { continue }
            $item = $line | ConvertFrom-Json
            if ($item.step -eq 'all') { $S.mode = 'done'; continue }
            $S.status[$item.step] = $item
            if ($item.step -eq 'account') { $S.action = if ($item.state -eq 'action') { $item } else { $null } }
            if ($item.state -eq 'fail') { $S.mode = 'fail' }
        }
        if ($S.action -and $S.opened -notcontains $S.action.url) { $S.opened += $S.action.url; Open-Page $S.action.url }
    }
    if ($ended -and $S.mode -eq 'running' -and -not $whole) {  # it stopped without a word
        $S.status['tools'] = [pscustomobject]@{ step = 'tools'; state = 'fail'; key = 'toolFailed'; values = @($S.log) }
        $S.mode = 'fail'
    }
    Show-Everything
    if ($S.mode -ne 'running') {
        $Timer.Stop()
        [void]$Window.Activate()
        if ($S.mode -eq 'done' -and -not $NoLaunch -and -not $Replay) { Open-App }
    }
}

function Save-Snapshot {
    $Window.UpdateLayout()
    $scale = 1.5; $page = $Ui.Page
    $picture = New-Object Windows.Media.Imaging.RenderTargetBitmap ([int]($page.ActualWidth * $scale)), ([int]($page.ActualHeight * $scale)), (96 * $scale), (96 * $scale), ([Windows.Media.PixelFormats]::Pbgra32)
    $picture.Render($page)
    $encoder = New-Object Windows.Media.Imaging.PngBitmapEncoder
    $encoder.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($picture))
    $S.shots++
    $file = [IO.File]::Create((Join-Path $Snapshots ('{0:00}-{1}.png' -f $S.shots, $S.mode)))
    $encoder.Save($file); $file.Dispose()
}

$Timer = New-Object Windows.Threading.DispatcherTimer
$Timer.Interval = [TimeSpan]::FromMilliseconds(150)
$Timer.Add_Tick({ try { Read-Events } catch { $Timer.Stop(); [void][Windows.MessageBox]::Show("$_", 'Local Audio TTS') } })

$Ui.Es.Add_Click({ $S.lang = 'es'; Show-Everything })
$Ui.En.Add_Click({ $S.lang = 'en'; Show-Everything })
$Ui.OpenPage.Add_Click({ if ($S.action) { Open-Page $S.action.url } })
$Ui.CopyCode.Add_Click({ if ($S.action.code) { [Windows.Clipboard]::SetText($S.action.code); $Ui.CopyCode.Content = Get-Text 'copied' } })
$Ui.Details.Add_Click({ Start-Process notepad "`"$($S.log)`"" })
$Ui.Credit.Add_MouseLeftButtonUp({ Open-Page 'https://ollerdev.com' })
$Ui.Main.Add_Click({ if ($S.mode -eq 'done') { Open-App; $Window.Close() } elseif ($S.mode -ne 'running') { Start-Work } })
$Window.Add_Closing({
    if ($S.process -and -not $S.process.HasExited) {
        $answer = [Windows.MessageBox]::Show((Get-Text 'stopAsk'), 'Local Audio TTS', 'YesNo', 'Question')
        if ($answer -ne 'Yes') { $_.Cancel = $true; return }
        & "$env:SystemRoot\System32\taskkill.exe" /T /F /PID $S.process.Id | Out-Null  # the installer started here, and its children
    }
    $Timer.Stop()
})
$Window.Add_ContentRendered({
    Show-Everything
    if ($Start) { Start-Work }
    if ($Snapshots) {
        $camera = New-Object Windows.Threading.DispatcherTimer
        $camera.Interval = [TimeSpan]::FromSeconds(1.5)
        $camera.Add_Tick({ Save-Snapshot; if ($Replay -or $S.mode -ne 'running') { $this.Stop(); $Window.Close() } })
        $camera.Start()
    }
})
[void]$Window.ShowDialog()
if ($S.events -and -not $Replay) { Remove-Item $S.events -ErrorAction SilentlyContinue }
