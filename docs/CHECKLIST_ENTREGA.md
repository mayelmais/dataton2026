# Checklist de entrega

## Técnica

- [x] Backend inicia y `python manage.py check` no reporta incidencias de configuración.
- [x] Pruebas de `apps.forecasting` completan correctamente.
- [x] Frontend pasa ESLint, TypeScript y Vite build.
- [x] API V1 responde los contratos de producción y sus 192 combinaciones alcaldía × servicio × horizonte fueron verificadas en QA.
- [x] Caso de demo principal y un caso de respaldo fueron recorridos contra API y UI.
- [x] Paquete `modelo_demanda_v1` validado por hash, JSON parseable y preservación de `null` de AGEB suprimida.

## Presentación

- [x] Guion de 3–5 minutos disponible en `Data/processed/modelo_demanda/etapa_m_2/`.
- [x] Pitches de 30 segundos, 1 minuto y 3 minutos disponibles.
- [x] Caso principal y respaldo incluyen cifras verificadas y advertencias de interpretación.
- [x] Preguntas difíciles de jueces y respuestas breves disponibles.

## Entrega y control

- [x] README raíz, metodología, limitaciones y versión final actualizados.
- [x] API V1 documentada en `Backend/API_V1.md`.
- [x] Auditoría de secretos y archivos locales registrada en M.3.
- [ ] **Verificación manual de repositorio limpio:** esta copia no contiene `.git`; reconectar el repositorio institucional, revisar `git status`, confirmar archivos a versionar y crear el tag `v1.0.0-dataton2026`.
- [ ] **Verificación manual final de presentación:** abrir el caso principal en el equipo que se usará para exponer, confirmar red/puertos locales y tener el caso de respaldo a la mano.
