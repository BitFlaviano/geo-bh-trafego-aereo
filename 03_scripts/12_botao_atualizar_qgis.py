"""Adiciona um botão "Atualizar voos" na barra de ferramentas do QGIS.

Instalação: copiar este arquivo para
  %APPDATA%/QGIS/QGIS4/profiles/default/python/startup.py
e reiniciar o QGIS. O botão recarrega as camadas cujo nome contém "vivo".

As camadas ao vivo também estão com recarga automática a cada 15 s no
projeto gerado por 09_criar_projeto_qgis.py; o botão serve para forçar a
atualização quando quiser.
"""
from qgis.PyQt.QtCore import QTimer
from qgis.utils import iface


def _instalar_botao() -> None:
    try:
        from qgis.PyQt.QtWidgets import QAction
        from qgis.core import QgsProject
        from qgis.utils import iface as aplicacao

        if aplicacao is None:
            QTimer.singleShot(3000, _instalar_botao)
            return

        # Evita duplicar o botão se o startup for executado mais de uma vez.
        for acao_existente in aplicacao.mainWindow().findChildren(QAction):
            if acao_existente.objectName() == "GeoBHAtualizar":
                return

        acao = QAction("⟳ Atualizar voos", aplicacao.mainWindow())
        acao.setObjectName("GeoBHAtualizar")
        acao.setToolTip("Recarregar as camadas de voos ao vivo")

        def atualizar() -> None:
            camadas = [
                camada for camada in QgsProject.instance().mapLayers().values()
                if "vivo" in camada.name().lower()
            ]
            for camada in camadas:
                try:
                    camada.reload()
                except Exception:
                    pass
            aplicacao.messageBar().pushInfo(
                "GeoBH", f"{len(camadas)} camada(s) ao vivo recarregada(s)"
            )

        acao.triggered.connect(atualizar)
        aplicacao.addToolBarIcon(acao)
    except Exception:
        pass  # falha silenciosa não impede o QGIS de abrir


QTimer.singleShot(3500, _instalar_botao)
