"""C1/B4/M8: SECRET_KEY obrigatória e forte, debug só no PC, cookies seguros."""
import os
import subprocess
import sys
import unittest

from base import RAIZ, PASTA_TEMP, app_mod, config


def subir_app(env_extra):
    """Importa o app num processo separado (como o WSGI faria) e devolve (código, saída)."""
    env = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "SESSION_COOKIE_SECURE")}
    env.update({"SQLITE_PATH": os.path.join(PASTA_TEMP, "config.db"), "LOG_DIR": os.path.join(PASTA_TEMP, "logs")})
    env.update(env_extra)
    codigo = "import app, config; print('SECURE=', app.app.config['SESSION_COOKIE_SECURE'], 'DEBUG=', config.MODO_DEBUG)"
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


class TestSecretKey(unittest.TestCase):
    def test_recusa_chave_ausente(self):
        codigo, saida = subir_app({})
        self.assertNotEqual(codigo, 0)
        self.assertIn("SECRET_KEY inválida", saida)

    def test_recusa_valor_de_exemplo(self):
        codigo, saida = subir_app({"SECRET_KEY": "cole-aqui-a-chave-gerada"})
        self.assertNotEqual(codigo, 0)
        self.assertIn("exemplo", saida)

    def test_recusa_chave_curta_ou_previsivel(self):
        self.assertNotEqual(subir_app({"SECRET_KEY": "abc123"})[0], 0)
        self.assertNotEqual(subir_app({"SECRET_KEY": "a" * 64})[0], 0)

    def test_flask_debug_no_env_nao_libera_chave_fraca(self):
        self.assertNotEqual(subir_app({"FLASK_DEBUG": "1"})[0], 0)

    def test_chave_forte_sobe_sem_debug_e_com_cookie_secure_por_padrao(self):
        codigo, saida = subir_app({"SECRET_KEY": "f3" * 8 + "a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4"})
        self.assertEqual(codigo, 0, saida)
        self.assertIn("SECURE= True", saida)
        self.assertIn("DEBUG= False", saida)


class TestConfigEmExecucao(unittest.TestCase):
    def test_cookies_de_sessao(self):
        cfg = app_mod.app.config
        self.assertTrue(cfg["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(cfg["SESSION_COOKIE_SAMESITE"], "Lax")
        self.assertEqual(cfg["PERMANENT_SESSION_LIFETIME"].total_seconds(), 8 * 3600)

    def test_senha_em_texto_puro_ignorada_fora_do_pc(self):
        self.assertEqual(config.ADMIN_PASSWORD, "")
        self.assertFalse(config.MODO_DEBUG)

    def test_limite_de_tamanho_da_requisicao(self):
        self.assertLessEqual(app_mod.app.config["MAX_CONTENT_LENGTH"], 64 * 1024)


if __name__ == "__main__":
    unittest.main()
