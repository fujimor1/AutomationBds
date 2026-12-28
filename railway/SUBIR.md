# Subir a Railway

**Aviso:** con `PANEL_ABIERTO=1` cualquiera que tenga la dirección ve nombres de víctimas y detenidos, cambia casos y
descarga los Excel. Para pruebas, usa datos inventados o pon usuario y clave (`INCIDENTES_WEB_USUARIO`,
`INCIDENTES_WEB_CLAVE`) en lugar de `PANEL_ABIERTO`.

Desde la carpeta del repositorio:

```
railway login
railway init
railway up
railway volume add --mount-path /datos
```

Variables del servicio (en la web de Railway):

| Variable | Valor |
|---|---|
| `RSS_FEEDS` | La dirección del feed (varias, separadas por comas) |
| `PANEL_ABIERTO` | `1` para entrar sin contraseña |

Subir los datos al volume (una sola vez; no vuelvas a subir los Excel o pisarás lo llenado):

```
railway volume files upload bds/BD_Incidentes.xlsx /bds/BD_Incidentes.xlsx
railway volume files upload bds/BD_Homicidios.xlsx /bds/BD_Homicidios.xlsx
railway volume files upload bds/BD_Detenciones.xlsx /bds/BD_Detenciones.xlsx
railway volume files upload bds/BD_RegistroProtestas.xlsx /bds/BD_RegistroProtestas.xlsx
railway volume files upload homicidios-rss/data/modelo_homicidios.joblib /homicidios-rss/data/modelo_homicidios.joblib
railway volume files upload detenciones-rss/data/modelo_delitos.joblib /detenciones-rss/data/modelo_delitos.joblib
railway volume files upload incidentes/incidentes-rss/data/modelo_accidentes.joblib /incidentes/incidentes-rss/data/modelo_accidentes.joblib
railway volume files upload protestas-rss/data/referencial/modelo_protestas.joblib /protestas-rss/data/referencial/modelo_protestas.joblib
```

Después reinicia el servicio y genera el dominio (`railway domain`).
