Attribute VB_Name = "MiseAJourPortefeuille"
' Macro VBA du tableau de bord Excel du portefeuille.
' Importer ce module (Alt+F11 > Fichier > Importer), enregistrer le classeur en .xlsm.
' 1. Actualise les requêtes Power Query ; 2. contrôle les projets sans donnée ;
' 3. exporte la synthèse et la liste des projets en rouge en PDF pour le comité de pilotage.
Option Explicit

Public Sub PreparerComite()
    Dim ws As Worksheet, cellule As Range, nbGris As Long, nbRouge As Long
    Dim chemin As String

    Application.ScreenUpdating = False
    ThisWorkbook.RefreshAll
    Application.CalculateUntilAsyncQueriesDone

    Set ws = ThisWorkbook.Worksheets("Projets")
    For Each cellule In ws.ListObjects("Projets").ListColumns("Météo").DataBodyRange
        Select Case cellule.Value
            Case "gris": nbGris = nbGris + 1
            Case "rouge": nbRouge = nbRouge + 1
        End Select
    Next cellule

    If nbGris > 0 Then
        If MsgBox(nbGris & " projet(s) sans donnée de coût ou de délai. Exporter quand même ?", _
                  vbYesNo + vbExclamation, "Contrôle avant comité") = vbNo Then GoTo Fin
    End If

    ' Filtre sur les projets en rouge, export PDF de la synthèse et de la liste filtrée
    ws.ListObjects("Projets").Range.AutoFilter Field:=12, Criteria1:="rouge"
    chemin = ThisWorkbook.Path & Application.PathSeparator & "Comite_portefeuille_" & Format(Date, "yyyy-mm-dd") & ".pdf"
    ThisWorkbook.Worksheets(Array("Synthèse", "Projets")).Select
    ActiveSheet.ExportAsFixedFormat Type:=xlTypePDF, Filename:=chemin, Quality:=xlQualityStandard, _
                                    IgnorePrintAreas:=False, OpenAfterPublish:=False
    ws.ListObjects("Projets").Range.AutoFilter Field:=12
    ThisWorkbook.Worksheets("Synthèse").Select
    MsgBox nbRouge & " projet(s) en rouge exporté(s) dans " & chemin, vbInformation, "Comité de pilotage"

Fin:
    Application.ScreenUpdating = True
End Sub
