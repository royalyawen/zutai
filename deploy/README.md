# FUXA 外网部署

这个目录是当前 FUXA + Node-RED + S7 仿真器的可部署快照。

## 本机或云服务器启动

```sh
git clone https://github.com/royalyawen/zutai.git
cd zutai
docker compose up -d --build
```

访问：

- FUXA: `http://服务器IP:1881`
- Node-RED: `http://服务器IP:1880`

如果云服务器有防火墙，需要放行 TCP `1881`。`1880` 是 Node-RED 管理端口，建议只在调试时开放，生产环境用防火墙限制来源 IP。

## 当前容器连接

- FUXA 的 `中试线plc` 已改为读取 Docker 内部服务 `s7sim:102`
- Node-RED 已改为推送历史回放到 `http://s7sim:15020/api/current-row`
- S7 仿真器配置来自 `deploy/s7sim/s7_simulator_config.json`

## 常用检查

```sh
docker compose ps
curl http://127.0.0.1:15020/api/status
curl 'http://127.0.0.1:1880/api/replay/control?action=status'
```

启动播放：

```sh
curl 'http://127.0.0.1:1880/api/replay/control?action=play'
```

暂停：

```sh
curl 'http://127.0.0.1:1880/api/replay/control?action=pause'
```

## 安全提醒

FUXA/Node-RED 是控制系统界面，不建议裸露公网长期运行。上线时建议至少做到：

- 云服务器安全组只放行 `1881`
- Node-RED `1880` 不对公网开放，或只允许你的固定 IP
- 给 FUXA 配置登录账号和强密码
- 如果需要域名和 HTTPS，用 Nginx/Caddy 反向代理到 `127.0.0.1:1881`
