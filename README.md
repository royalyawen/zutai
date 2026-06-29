# zutai FUXA deployment

当前仓库用于部署 FUXA 组态画面、Node-RED 历史回放和 S7 仿真器。

## 快速启动

```sh
docker compose up -d --build
```

默认端口：

- FUXA: `http://服务器IP:1881`
- Node-RED: `http://服务器IP:1880`

详细说明见 [deploy/README.md](deploy/README.md)。

## GitHub 说明

GitHub 只能托管代码和部署文件，FUXA 这种后端应用不能直接用 GitHub Pages 运行。要外网访问，需要把这个仓库部署到云服务器、Render/Railway/Fly.io 等容器平台，或用 Cloudflare Tunnel/ngrok 暴露本机服务。
