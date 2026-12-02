; Both native T4 event paths call here with the protected inverse angle in R2.
; The dedicated FDB8-FDD7 bank prevents nested crank IRQs from observing scratch.
; ASC0 handlers copy interrupted R0 on entry. Preserve it in the private bank.
; CALLS after SCXT and NOP after POP CP separate CP writes from GPR use.
base 0x3E700
        mov 0xFDB8,r0
        mov 0xFDBC,r2
        scxt CP,#0xFDB8
        calls 0x3E800
        ; UPDATE returns an angle 0..63 or FF for native timing.
        jb r4.7,release_episode
        cpl r4
        movbz r4,RL4
        cmp r2,r4
        jmpr cc_NC,stock_split
        mov r2,r4
        calls 0x3F036
        movb RL4,#31
        orb 0xD802,RL4
        jmpr cc_UC,stock_split
release_episode:
        calls 0x3F04E
stock_split:
        pop CP
        nop
        mov r2,0xFDBC
        mov r0,r2
        andb RL0,#0x0F
        rets
