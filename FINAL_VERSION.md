# Versión final congelada — Datatón 2026

## Identificación

- **Versión de producción:** `modelo_demanda_v1`, versión `1.0.0`.
- **Fecha de freeze:** 16 de septiembre de 2026.
- **Paquete consumido por la aplicación:** `Data/production/modelo_demanda_v1/`.
- **Contrato de API:** [Backend/API_V1.md](Backend/API_V1.md).

## Alcance congelado

Quedan congelados los resultados municipales, las bandas LOW/CENTRAL/HIGH, las localizaciones AGEB, las capas DENUE, el contrato de datos de producción y el modelo conductual M1. La aplicación sirve el paquete congelado; no reestima modelos ni recalcula demanda en tiempo de consulta.

La verificación de freeze compara los nueve archivos publicados contra los hashes SHA-256 del `manifest_produccion.json`. Sus resultados se registran en `Data/processed/modelo_demanda/etapa_m_3/validaciones_freeze_final.csv`.

## Estado de entrega

- API V1 documentada y verificada contra el paquete congelado.
- Backend Django y pruebas de `apps.forecasting` verificados en la auditoría M.3.
- Frontend verificado con ESLint, TypeScript y Vite build en la auditoría M.3.
- Casos de demo y relato final: `Data/processed/modelo_demanda/etapa_m_2/`.

## Control de versiones

Este workspace fue entregado **sin directorio `.git`**, por lo que no es posible identificar un hash de commit existente desde esta copia. Antes de publicar o mover la entrega, inicialice o reconecte el repositorio Git institucional, revise los cambios de esta entrega y cree el commit sugerido `chore: freeze final modelo demanda v1.0.0`, seguido del tag `v1.0.0-dataton2026`.

No se realizó `push`, despliegue ni modificación del paquete de producción durante el freeze M.3.
