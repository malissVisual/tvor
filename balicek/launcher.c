/*
 * Tvor.app/Contents/MacOS/Tvor – spouštěč s vestavěným Pythonem.
 *
 * Proč vlastní binárka a ne skript: macOS přiděluje oprávnění (Zpřístupnění, Záznam obrazovky, Automatizace,
 * Plný přístup k disku) PROCESU podle jeho podpisu.  Když celý Tvor (agent i overlay) běží jako tahle binárka
 * podepsaná Developer ID s pevným bundle ID cz.tvor.agent, oprávnění patří „Tvorovi“ a přežijí každou aktualizaci.
 *
 *   Tvor                → spustí Resources/zavadec.py (připraví kód a pustí agenta)
 *   Tvor <argumenty>    → chová se jako python (agent tak pouští overlay.py, `-m playwright` …)
 */
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void fail(PyStatus st, PyConfig *cfg) {
    PyConfig_Clear(cfg);
    if (PyStatus_IsExit(st)) exit(st.exitcode);
    Py_ExitStatusException(st);
}

int main(int argc, char **argv) {
    char raw[PATH_MAX], exe[PATH_MAX], res[PATH_MAX], home[PATH_MAX], boot[PATH_MAX];
    uint32_t n = sizeof raw;
    if (_NSGetExecutablePath(raw, &n) != 0 || !realpath(raw, exe)) {
        fprintf(stderr, "Tvor: nenašel jsem sám sebe\n");
        return 1;
    }
    char *slash = strrchr(exe, '/');                          /* …/Contents/MacOS/Tvor → …/Contents */
    size_t len = slash ? (size_t)(slash - exe) : 0;
    snprintf(res, sizeof res, "%.*s/../Resources", (int)len, exe);
    snprintf(home, sizeof home, "%s/python", res);
    snprintf(boot, sizeof boot, "%s/zavadec.py", res);

    PyStatus st;
    PyConfig cfg;
    PyConfig_InitPythonConfig(&cfg);
    cfg.use_environment = 0;                                  /* cizí PYTHONPATH/PYTHONHOME nás nerozbije */
    cfg.user_site_directory = 0;
    st = PyConfig_SetBytesString(&cfg, &cfg.home, home);
    if (PyStatus_Exception(st)) fail(st, &cfg);
    st = PyConfig_SetBytesString(&cfg, &cfg.executable, exe);
    if (PyStatus_Exception(st)) fail(st, &cfg);
    st = PyConfig_SetBytesString(&cfg, &cfg.program_name, exe);
    if (PyStatus_Exception(st)) fail(st, &cfg);
    /* .pyc nesmí vznikat uvnitř Tvor.app: každý nový soubor v balíčku rozbije jeho podpis
     * (codesign --verify: „a sealed resource is missing or invalid“).  Jdou do mezipaměti uživatele. */
    const char *uzivatel = getenv("HOME");
    if (uzivatel && *uzivatel) {
        char pyc[PATH_MAX];
        snprintf(pyc, sizeof pyc, "%s/Library/Caches/cz.tvor.agent/pycache", uzivatel);
        st = PyConfig_SetBytesString(&cfg, &cfg.pycache_prefix, pyc);
        if (PyStatus_Exception(st)) fail(st, &cfg);
    } else {
        cfg.write_bytecode = 0;
    }

    if (argc <= 1 || strncmp(argv[1], "-psn_", 5) == 0) {     /* dvojklik / open -a / LaunchAgent */
        char *args[] = {exe, boot};
        st = PyConfig_SetBytesArgv(&cfg, 2, args);
    } else {
        st = PyConfig_SetBytesArgv(&cfg, argc, argv);
    }
    if (PyStatus_Exception(st)) fail(st, &cfg);
    st = Py_InitializeFromConfig(&cfg);
    if (PyStatus_Exception(st)) fail(st, &cfg);
    PyConfig_Clear(&cfg);
    return Py_RunMain();
}
