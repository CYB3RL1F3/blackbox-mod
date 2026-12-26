/*
 * Tools > Main "Monitoring:" Off / On (2.6): whether the title bar shows its CPU / RAM readout (monitor.c). A global
 * setting, saved in settings.tml as "monitoring" with the other Tools settings. Its store entry comes from the global
 * defaults (master.c master_defaults, bank 1: On); its registration and its Tools row exist only with bank 2
 * (chopmode_b2.c chop_rows_register / chop_rows_page -> monitor.c). Without bank 2 the entry is unregistered: stock's
 * settings writer skips it (FUN_0808fa28: no xml name, no attribute) and nothing reads it.
 */
#ifndef MONITOR_H
#define MONITOR_H
#define P_MON 0x16e        /* free in stock and in ours (test_monmode.py: the booted registry) */
#define MON_DEFAULT 1      /* On */
#endif
