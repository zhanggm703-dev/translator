// Organization: zhanggaoming
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { resolve } from 'path'

export default defineConfig(({ mode }) => {
  // 加载环境变量（.env, .env.production, .env.development 等）
  const env = loadEnv(mode, process.cwd(), '')
  // 构建版本号（每次构建生成，用于前端版本校验/自动刷新）
  const BUILD_ID = Date.now().toString()

  return {
    plugins: [
      vue(),

      // Element Plus 按需自动导入
      AutoImport({
        resolvers: [ElementPlusResolver()],
        imports: ['vue', 'vue-router'],
        // 生成类型声明文件，IDE 提示更准确
        dts: 'src/auto-imports.d.ts',
      }),
      Components({
        resolvers: [ElementPlusResolver()],
        // 生成组件类型声明文件
        dts: 'src/components.d.ts',
      }),

      // 产出版本文件 version.json（前端定时比对，过期自动刷新）
      {
        name: 'emit-version-json',
        generateBundle() {
          this.emitFile({
            type: 'asset',
            fileName: 'version.json',
            source: JSON.stringify({ version: BUILD_ID, builtAt: new Date().toISOString() }),
          })
        },
      },
    ],

    // 路径别名
    resolve: {
      alias: {
        '@': resolve(__dirname, 'src'),
      },
      // 省略扩展名的文件类型
      extensions: ['.mjs', '.js', '.ts', '.jsx', '.tsx', '.json', '.vue'],
    },

    // 全局常量（编译时替换）
    define: {
      __APP_VERSION__: JSON.stringify('2.0.0'),
      __BUILD_ID__: JSON.stringify(BUILD_ID),
      // API 基础路径，生产环境可通过环境变量覆盖
      __API_BASE_URL__: JSON.stringify(env.VITE_API_BASE_URL || '/'),
    },

    // 开发服务器配置
    server: {
      host: '0.0.0.0',
      port: 5173,
      // 开发环境代理（生产环境由 Nginx 处理）
      proxy: {
        '/api': {
          target: 'http://localhost:8000',
          changeOrigin: true,
          // 如果后端路径不含 /api 前缀，启用下面的 rewrite
          // rewrite: (path) => path.replace(/^\/api/, ''),
        },
        '/ws': {
          target: 'http://localhost:8000',
          changeOrigin: true,
          ws: true,
        },
      },
    },

    // 构建配置
    build: {
      // 输出目录
      outDir: 'dist',
      // 静态资源目录
      assetsDir: 'assets',
      // 生成 source map（生产环境关闭以减小体积）
      sourcemap: false,
      // CSS 代码拆分
      cssCodeSplit: true,
      // 压缩器（使用 esbuild，比 terser 更快）
      minify: 'esbuild',
      // chunk 大小警告阈值（Element Plus 单包约 800KB，设 1500KB 合理）
      chunkSizeWarningLimit: 1500,

      rollupOptions: {
        output: {
          // 手动拆包：分离第三方库，优化缓存命中率
          manualChunks: {
            'vue-vendor': ['vue', 'vue-router'],
            'element-plus': ['element-plus'],
            'axios': ['axios'],
          },
          // 静态资源命名策略
          chunkFileNames: 'assets/js/[name]-[hash].js',
          entryFileNames: 'assets/js/[name]-[hash].js',
          assetFileNames: 'assets/[ext]/[name]-[hash].[ext]',
        },
      },

      // 构建目标浏览器
      target: 'es2015',

      // 将小于此阈值的资源内联为 base64
      assetsInlineLimit: 4096, // 4KB
    },

    // CSS 配置
    css: {
      // CSS Modules 配置
      modules: {
        localsConvention: 'camelCaseOnly',
      },
      // 预处理器选项
      preprocessorOptions: {
        // 如果将来使用 scss，在此配置
        // scss: {
        //   additionalData: `@use "@/styles/variables.scss" as *;`,
        // },
      },
    },

    // 依赖预构建优化
    optimizeDeps: {
      include: [
        'vue',
        'vue-router',
        'axios',
        'element-plus',
        // 按需预构建 Element Plus 组件，加速开发启动
        '@element-plus/icons-vue',
      ],
    },
  }
})
