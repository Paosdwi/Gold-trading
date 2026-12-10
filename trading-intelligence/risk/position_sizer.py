# -*- coding: utf-8 -*-
"""
部位計算器 position_sizer.py — Project Trading Intelligence 風控模組
更新日期：2026-12-10（台灣時間 UTC+8）— Vest Instant 帳戶確認版（修訂版）

商品：XAUUSD（黃金）
平台：Vest Market — Instant 帳戶（2026-12-10 使用者確認）
資金：2,500 USD，已確認（2026-12-10 使用者確認）；使用前請再確認最新餘額。

【已確認事實，2026-12-10 使用者確認】
- Vest Markets Instant 帳戶，直接購買，不用考核、不用再考，賺到錢可直接出金。
- 帳戶大小 $2,500 USD，總虧損上限 $100，賠 $100 帳戶就結束（即總回撤 4%）。
- 分潤比例：使用者表示約 95% 歸使用者，待在出金畫面核實（語氣不完全確定，非官方確認數字）。
- 點差、手續費、資金費率（funding rate）、合約乘數：待使用者提供，本程式不編數字。
  本程式預設以 XAUUSD 1 lot = 100 oz 試算（價格每移動 1 USD，1 lot 損益 100 USD），
  僅為試算假設，不得視為 Vest 正式規格。

【已確認的新風控（2026-12-10 使用者選定，以此為準）】
- 單筆風險 $10（0.4%）：需連虧 10 筆才賠滿 $100。
- 每日虧損上限 $20（0.8%）：虧 2 筆即停手。
- 總硬上限 $100（4%）：賠滿即帳戶結束。
- 每日最多 10 筆仍為上限，但每日 $20 才是實際 binding 的限制。
- 1:2 止盈時一筆贏 $20。
- 舊「連虧 3 筆停手」已被每日 $20 取代：以 $10／筆計，2 筆連虧即達 $20 上限，
  會比 3 筆先停手；本程式不再並列兩套衝突的停手規則，只以每日 $20 為準。
- 禁止馬丁格爾及無限制攤平（仍有效）。

【舊暫定風控 — 已作廢，不得用於實盤 sizing】
- 單筆風險上限 0.8%（$20）= 總額度 $100 的 20%，連虧 5 筆就爆掉。
- 每日虧損上限 2%（$50）= 總額度 $100 的 50%。
- 每週虧損上限 5%（$125）已超過 $100 總上限。
- 以上三個數字僅作對照，本程式在輸出中明確標註「已作廢」。
- 每週無獨立上限，以總硬上限 $100 為準（使用者若想另設每週上限再確認）。

核心原則：不保證獲利；計算結果僅為風控試算。
僅使用 Python 3.12 標準函式庫。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass, field

# ---------------------------------------------------------------------------
# 已確認的 Vest Instant 帳戶事實（2026-12-10 使用者確認）
# ---------------------------------------------------------------------------
VEST_ACCOUNT_TYPE_CONFIRMED = "instant"   # Instant 帳戶，直接購買，不用考核
VEST_ACCOUNT_SIZE_USD = 2500.0            # 帳戶大小（USD，已確認）
VEST_MAX_LOSS_USD = 100.0                 # 總虧損上限（USD，已確認；賠滿即帳戶結束）
VEST_MAX_DRAWDOWN_PCT = 4.0               # 100 / 2500 = 4%（計算值）
VEST_ACCOUNT_TYPES = ("instant", "1-step", "unknown")

# 已確認的新風控（2026-12-10 使用者選定）
DEFAULT_RISK_USD = 10.0                   # 單筆風險 $10（0.4%），已確認
DEFAULT_RISK_PCT_NEW = 0.4                # 10 / 2500 = 0.4%
DEFAULT_DAILY_LOSS_USD = 20.0             # 每日虧損上限 $20（0.8%），已確認；虧 2 筆即停手
DEFAULT_DAILY_LOSS_PCT_NEW = 0.8          # 20 / 2500 = 0.8%

# ---------------------------------------------------------------------------
# 舊暫定風控 — 已作廢（僅作對照，不得用於實盤 sizing）
# ---------------------------------------------------------------------------
VOID_SINGLE_RISK_PCT = 0.8    # 舊單筆上限 0.8% = $20 = 總額度 20%，5 連虧爆掉
VOID_DAILY_LOSS_PCT = 2.0     # 舊每日上限 2% = $50 = 總額度 50%
VOID_WEEKLY_LOSS_PCT = 5.0    # 舊每週上限 5% = $125，已超過 $100 總上限
VOID_NOTE = "已作廢，不得用於實盤 sizing"

# 仍有效的上限：每日最多 10 筆（上限，但每日 $20 才是實際 binding 的限制）
DEFAULT_MAX_TRADES_PER_DAY = 10
MIN_LOT = 0.01                   # 最小手數
LOT_STEP = 0.01                  # 手數取整單位
DEFAULT_CONTRACT_MULTIPLIER = 100.0  # 1 lot = 100 oz；1 USD 移動 = 100 USD/lot（假設，待使用者提供 Vest 實際規格）
DEFAULT_BALANCE_EXAMPLE = 2500.0    # 參考資金（2026-12-10 使用者確認為 2,500 USD）
DEFAULT_SL_EXAMPLE = 5.0            # 範例停損距離（USD/oz）

CONFIRMED_NOTE = "已確認（2026-12-10）"
TO_PROVIDE_NOTE = "待使用者提供"


def survival_losses(risk_usd: float, max_loss_usd: float = VEST_MAX_LOSS_USD) -> int:
    """單筆風險金額下，需要幾筆連虧才會賠滿總上限（向下取整）。"""
    if risk_usd <= 0:
        return 0
    return int(max_loss_usd // risk_usd)


SURVIVAL_TABLE = {
    5.0: survival_losses(5.0),    # 20 筆
    10.0: survival_losses(10.0),  # 10 筆
    20.0: survival_losses(20.0),  # 5 筆（舊值，已作廢）
}


@dataclass
class SizingResult:
    """部位計算結果，可轉 JSON。"""
    balance: float
    balance_confirmed: bool
    risk_pct: float
    risk_usd: float                 # 本筆風險金額（USD，Vest Instant 模式的主要輸入）
    stop_loss_distance: float  # USD/oz
    entry_price: float | None
    contract_multiplier: float
    risk_amount: float          # 本筆可承受虧損金額（USD）= risk_usd
    suggested_lots: float       # 向下取整到 0.01 lot
    raw_lots: float             # 取整前手數
    pnl_per_1_usd: float        # 價格每移動 1 USD 的損益（USD）
    take_profit_distance: float  # 1:2 止盈距離（USD/oz）
    take_profit_amount: float    # 1:2 止盈金額（USD，毛利，未扣分潤）
    net_take_profit_amount: float = 0.0  # 分潤後實拿（USD，毛利 × 分潤比例）
    profit_split_pct: float = 95.0       # 分潤比例 %（使用者表示約 95%，待在出金畫面核實）
    take_profit_price: float | None = None  # 有進場價時才計算（以多頭為例）
    stop_loss_price: float | None = None    # 有進場價時才計算（以多頭為例）
    vest_account_type: str = VEST_ACCOUNT_TYPE_CONFIRMED
    vest_max_drawdown_pct: float | None = VEST_MAX_DRAWDOWN_PCT
    vest_max_loss_usd: float = VEST_MAX_LOSS_USD
    daily_loss_limit_usd: float = DEFAULT_DAILY_LOSS_USD
    remaining_after_one_loss_usd: float = 0.0   # 賠掉本筆後，距離爆倉還剩多少 USD
    max_consecutive_losses_to_blowup: int = 0   # 以本筆風險金額計，還能承受幾筆連虧才賠滿 $100
    losses_to_daily_limit: int = 0              # 以本筆風險計，幾筆虧損即達每日 $20 上限
    survival_table: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    limit_checks: dict = field(default_factory=dict)
    vest_checks: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 核心計算
# ---------------------------------------------------------------------------

def floor_to_step(value: float, step: float = LOT_STEP) -> float:
    """向下取整到指定單位（避免浮點誤差）。"""
    return math.floor(value / step + 1e-9) * step


def calculate_position_size(balance: float, risk_pct: float | None = None,
                            risk_usd: float | None = None,
                            stop_loss_distance: float = DEFAULT_SL_EXAMPLE,
                            entry_price: float | None = None,
                            contract_multiplier: float = DEFAULT_CONTRACT_MULTIPLIER,
                            reward_risk_ratio: float = 2.0,
                            vest_max_loss_usd: float = VEST_MAX_LOSS_USD,
                            daily_loss_limit_usd: float = DEFAULT_DAILY_LOSS_USD,
                            profit_split_pct: float = 95.0) -> SizingResult:
    """依帳戶餘額、停損距離與合約規格計算手數（Vest Instant 模式）。

    分潤：毛利按分潤比例計算實拿（預設約 95%，使用者表示，待在出金畫面核實）；
    虧損則假設由使用者全額承擔（此為假設，虧損是否也分攤待核實）。

    公式：
      風險金額 = 單筆風險 USD（優先輸入；若未提供則由風險 % 換算）
      建議手數 = 風險金額 ÷（停損距離 × 合約乘數），向下取整到 0.01 lot
      每 1 USD 波動損益 = 建議手數 × 合約乘數
      止盈距離（1:2）= 停損距離 × 2；止盈金額 = 風險金額 × 2
      距離爆倉還剩 = 總虧損上限 $100 − 本筆風險金額
      還能承受連虧筆數 = floor($100 ÷ 本筆風險金額)
      幾筆虧損達每日上限 = floor($20 ÷ 本筆風險金額)
    """
    if balance <= 0:
        raise ValueError("帳戶餘額必須大於 0。")
    if stop_loss_distance <= 0:
        raise ValueError("停損距離必須大於 0（USD/oz）。")
    if contract_multiplier <= 0:
        raise ValueError("合約乘數必須大於 0。")
    if reward_risk_ratio <= 0:
        raise ValueError("盈虧比必須大於 0。")
    if vest_max_loss_usd <= 0:
        raise ValueError("Vest 總虧損上限必須大於 0（USD）。")
    if daily_loss_limit_usd <= 0:
        raise ValueError("每日虧損上限必須大於 0（USD）。")

    if risk_usd is not None:
        if risk_usd <= 0:
            raise ValueError("單筆風險金額必須大於 0（USD）。")
        risk_amount = risk_usd
        risk_pct_value = risk_usd / balance * 100.0
    elif risk_pct is not None:
        if risk_pct <= 0:
            raise ValueError("單筆風險 % 必須大於 0。")
        risk_pct_value = risk_pct
        risk_amount = balance * risk_pct / 100.0
    else:
        risk_amount = DEFAULT_RISK_USD
        risk_pct_value = DEFAULT_RISK_PCT_NEW

    raw_lots = risk_amount / (stop_loss_distance * contract_multiplier)
    suggested_lots = round(floor_to_step(raw_lots), 2)

    warnings: list[str] = []
    if suggested_lots < MIN_LOT:
        warnings.append(
            f"計算手數 {raw_lots:.4f} lot 低於最小手數 {MIN_LOT} lot："
            f"若堅持此停損距離，實際下單 {MIN_LOT} lot 的虧損將超過設定風險，"
            "建議放大停損距離或放棄交易，不得以小手數硬湊。"
        )
        suggested_lots = 0.0  # 低於最小手數時不給出可執行手數，避免誤導

    # Vest 硬上限檢查：單筆風險不得達到或超過總虧損上限 $100
    if risk_amount >= vest_max_loss_usd:
        warnings.append(
            f"硬上限違規：單筆風險 {risk_amount:.2f} USD 已達到或超過 Vest 總虧損上限 "
            f"{vest_max_loss_usd:.2f} USD，一筆虧損就可能讓帳戶結束，絕對不得以此風險交易。"
        )
        suggested_lots = 0.0
    elif risk_amount > daily_loss_limit_usd:
        warnings.append(
            f"每日上限違規：單筆風險 {risk_amount:.2f} USD 已超過每日虧損上限 "
            f"{daily_loss_limit_usd:.2f} USD，一筆虧損就觸及當日停手線，請降低單筆風險。"
        )
    elif risk_amount >= vest_max_loss_usd * 0.20:
        warnings.append(
            f"高風險警告：單筆風險 {risk_amount:.2f} USD 已達總虧損上限 "
            f"{vest_max_loss_usd:.2f} USD 的 {risk_amount / vest_max_loss_usd * 100:.0f}%"
            f"，只需 {survival_losses(risk_amount, vest_max_loss_usd)} 筆連虧就爆掉。"
            "建議改用 $10（10 筆）。"
        )

    pnl_per_1_usd = round(suggested_lots * contract_multiplier, 2)
    tp_distance = stop_loss_distance * reward_risk_ratio
    tp_amount = risk_amount * reward_risk_ratio
    # 分潤後實拿：毛利 × 分潤比例（預設約 95%，待在出金畫面核實）；
    # 虧損假設由使用者全額承擔（假設，虧損是否也分攤待核實）。
    net_tp_amount = round(tp_amount * profit_split_pct / 100.0, 2)

    # 有進場價時才計算止盈／停損價（以下以「多頭」為例；空頭方向相反）
    tp_price = round(entry_price + tp_distance, 2) if entry_price is not None else None
    sl_price = round(entry_price - stop_loss_distance, 2) if entry_price is not None else None

    remaining = round(vest_max_loss_usd - risk_amount, 2)
    max_consec = survival_losses(risk_amount, vest_max_loss_usd)
    to_daily = int(daily_loss_limit_usd // risk_amount) if risk_amount > 0 else 0

    return SizingResult(
        balance=balance, balance_confirmed=True, risk_pct=round(risk_pct_value, 4),
        risk_usd=round(risk_amount, 2),
        stop_loss_distance=stop_loss_distance, entry_price=entry_price,
        contract_multiplier=contract_multiplier, risk_amount=round(risk_amount, 2),
        suggested_lots=suggested_lots, raw_lots=round(raw_lots, 4),
        pnl_per_1_usd=pnl_per_1_usd, take_profit_distance=round(tp_distance, 2),
        take_profit_amount=round(tp_amount, 2),
        net_take_profit_amount=net_tp_amount,
        profit_split_pct=profit_split_pct,
        take_profit_price=tp_price, stop_loss_price=sl_price,
        vest_max_loss_usd=vest_max_loss_usd,
        daily_loss_limit_usd=daily_loss_limit_usd,
        remaining_after_one_loss_usd=remaining,
        max_consecutive_losses_to_blowup=max_consec,
        losses_to_daily_limit=to_daily,
        survival_table={f"${k:g}": v for k, v in SURVIVAL_TABLE.items()},
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 上限檢查 — 已確認數字為準；舊暫定上限只作對照（已作廢）
# ---------------------------------------------------------------------------

def check_limits(result: SizingResult,
                 daily_loss_usd: float | None = None,
                 trades_today: int | None = None,
                 max_trades_per_day: int = DEFAULT_MAX_TRADES_PER_DAY) -> SizingResult:
    """上限檢查（已確認數字為準）。

    已確認：單筆 $10、每日上限 $20（虧 2 筆即停手）、總硬上限 $100。
    舊「連虧 3 筆停手」已被每日 $20 取代：以 $10／筆計，2 筆連虧即達 $20 上限，
    會比 3 筆先停手；本程式不再並列兩套衝突的停手規則，只以每日 $20 為準。
    每日最多 10 筆仍為上限，但每日 $20 才是實際 binding 的限制。
    舊 0.8%／2%／5% 只列出對照與作廢原因，不再用它們判斷通過／超限。
    """
    checks: dict = {}
    warnings = list(result.warnings)

    # 已確認：單筆風險 $10（0.4%）
    checks["單筆風險（已確認）"] = {
        "limit_usd": 10.0, "limit_pct": 0.4, "actual_usd": result.risk_amount,
        "passed": result.risk_amount <= 10.0,
        "status": CONFIRMED_NOTE,
    }
    if result.risk_amount > 10.0:
        warnings.append(
            f"單筆風險 ${result.risk_amount:.2f} 超過已確認上限 $10（0.4%）：請降低風險或放棄交易。"
        )

    # 已確認：每日虧損上限 $20（0.8%），虧 2 筆即停手
    if daily_loss_usd is not None:
        checks["每日虧損上限（已確認）"] = {
            "limit_usd": result.daily_loss_limit_usd, "actual_usd": daily_loss_usd,
            "passed": daily_loss_usd < result.daily_loss_limit_usd,
            "status": CONFIRMED_NOTE,
            "note": f"虧 {result.losses_to_daily_limit} 筆即達 $20 上限，停手。",
        }
        if daily_loss_usd >= result.daily_loss_limit_usd:
            warnings.append(
                f"今日累計虧損 ${daily_loss_usd:.2f} 已達每日上限 ${result.daily_loss_limit_usd:.2f}："
                "停止當日交易。"
            )
    else:
        checks["每日虧損上限（已確認）"] = {
            "limit_usd": result.daily_loss_limit_usd, "limit_pct": 0.8, "actual_usd": None,
            "note": f"未提供今日累計虧損，無法檢查；上限 ${result.daily_loss_limit_usd:.2f}（0.8%），"
                    f"虧 {result.losses_to_daily_limit} 筆即停手。",
            "status": CONFIRMED_NOTE,
        }

    # 總硬上限 $100（已確認）：今日累計虧損不得接近它
    checks["總虧損硬上限（已確認）"] = {
        "limit_usd": result.vest_max_loss_usd, "limit_pct": 4.0,
        "note": "賠滿 $100 帳戶即結束；每日上限 $20 僅為其 20%，留有緩衝。",
        "status": CONFIRMED_NOTE,
    }

    # 每日最多 10 筆（上限仍有效，但每日 $20 才是實際 binding 的限制）
    if trades_today is not None:
        checks["每日交易筆數上限"] = {
            "limit": max_trades_per_day, "actual": trades_today,
            "passed": trades_today < max_trades_per_day,
            "status": "上限仍有效；但每日 $20 才是實際 binding 的限制",
        }
        if trades_today >= max_trades_per_day:
            warnings.append(
                f"今日已交易 {trades_today} 筆，觸及每日上限 {max_trades_per_day} 筆：停止當日交易。"
            )
    else:
        checks["每日交易筆數上限"] = {
            "limit": max_trades_per_day, "actual": None,
            "note": f"未提供今日交易筆數，無法檢查；上限 {max_trades_per_day} 筆，"
                    "但每日 $20 才是實際 binding 的限制。",
            "status": "上限仍有效",
        }

    # 舊暫定上限對照（已作廢）
    checks["舊單筆上限 0.8%（對照）"] = {
        "old_limit_usd": round(result.balance * VOID_SINGLE_RISK_PCT / 100.0, 2),
        "status": VOID_NOTE,
        "note": "舊 $20 = 總額度 $100 的 20%，連虧 5 筆就爆掉，已作廢。",
    }
    checks["舊每日上限 2%（對照）"] = {
        "old_limit_usd": round(result.balance * VOID_DAILY_LOSS_PCT / 100.0, 2),
        "status": VOID_NOTE,
        "note": "舊 $50 = 總額度 $100 的 50%，已作廢；新每日上限為 $20。",
    }
    checks["舊每週上限 5%（對照）"] = {
        "old_limit_usd": round(result.balance * VOID_WEEKLY_LOSS_PCT / 100.0, 2),
        "status": VOID_NOTE,
        "note": "舊 $125 已超過 Vest 總虧損上限 $100，已作廢；每週無獨立上限，以總硬上限 $100 為準。",
    }
    checks["舊連虧 3 筆停手（對照）"] = {
        "status": "已被每日 $20 取代",
        "note": "以 $10／筆計，2 筆連虧即達 $20 每日上限，會比 3 筆先停手；"
                "不再並列兩套衝突的停手規則，只以每日 $20 為準。",
    }

    # 禁止馬丁格爾及無限制攤平（原則提醒，非數值檢查）
    checks["禁止馬丁格爾及無限制攤平"] = {
        "rule": "虧損後不得加倍加碼、不得無限制攤平；每筆交易皆須獨立計算停損與手數。",
        "status": "仍有效",
    }

    result.limit_checks = checks
    result.warnings = warnings
    return result

# ---------------------------------------------------------------------------
# Vest Instant 帳戶規則檢查（已確認事實，2026-12-10）
# ---------------------------------------------------------------------------

def check_vest_rules(result: SizingResult,
                     vest_account_type: str = VEST_ACCOUNT_TYPE_CONFIRMED,
                     vest_max_drawdown_pct: float | None = VEST_MAX_DRAWDOWN_PCT,
                     vest_max_loss_usd: float = VEST_MAX_LOSS_USD,
                     vest_daily_drawdown_pct: float | None = None,
                     daily_loss_limit_usd: float = DEFAULT_DAILY_LOSS_USD) -> SizingResult:
    """Vest Instant 帳戶規則檢查（已確認事實）。

    已確認：Instant 帳戶，直接購買不用考核，賺到錢可直接出金；
    帳戶大小 $2,500，總虧損上限 $100（總回撤 4%），賠滿即帳戶結束。
    未確認：分潤比例、點差、手續費、資金費率、每日回撤上限、合約乘數
    （皆為「待使用者提供」，本程式不假設數字）。
    """
    vest: dict = {}
    warnings = list(result.warnings)
    result.vest_account_type = vest_account_type
    result.vest_max_drawdown_pct = vest_max_drawdown_pct
    result.vest_max_loss_usd = vest_max_loss_usd
    result.daily_loss_limit_usd = daily_loss_limit_usd

    type_label = {"instant": "Instant（已確認：直接購買，不用考核）",
                  "1-step": "1-Step（與本次確認不符，請檢查）",
                  "unknown": "未知（待確認）"}.get(vest_account_type, vest_account_type)
    vest["帳戶類型"] = {"value": vest_account_type, "label": type_label,
                      "status": "已確認（2026-12-10）" if vest_account_type == "instant" else TO_PROVIDE_NOTE}
    vest["帳戶大小"] = {"value_usd": result.balance, "status": "已確認（2026-12-10）"}
    vest["總虧損上限（硬上限）"] = {
        "value_usd": vest_max_loss_usd,
        "value_pct": vest_max_drawdown_pct,
        "label": f"${vest_max_loss_usd:g}（{vest_max_drawdown_pct}%）",
        "status": "已確認（2026-12-10）；賠滿即帳戶結束",
    }
    vest["每日虧損上限（已確認）"] = {
        "value_usd": daily_loss_limit_usd,
        "value_pct": round(daily_loss_limit_usd / result.balance * 100, 2) if result.balance else None,
        "label": f"${daily_loss_limit_usd:g}，虧 {result.losses_to_daily_limit} 筆即停手",
        "status": "已確認（2026-12-10）",
    }
    vest["每日回撤上限"] = {
        "value_pct": vest_daily_drawdown_pct,
        "label": f"{vest_daily_drawdown_pct}%" if vest_daily_drawdown_pct is not None else TO_PROVIDE_NOTE,
        "status": TO_PROVIDE_NOTE,
    }
    vest["分潤比例"] = {
        "value_pct": 95.0,
        "label": "約 95% 歸使用者",
        "status": "使用者表示約 95%，待在出金畫面核實（語氣不完全確定，非官方確認數字）",
        "note": "以單筆 $10、1:2 為例：毛利 $20，分潤後實拿約 $19；虧損 $10 假設由使用者全額承擔"
                "（此為假設，虧損是否也分攤待核實）。",
    }
    vest["點差／手續費／資金費率"] = {"value": None, "status": TO_PROVIDE_NOTE}
    vest["合約乘數"] = {
        "value": result.contract_multiplier,
        "status": "假設試算（1 lot = 100 oz），" + TO_PROVIDE_NOTE,
    }

    # 硬上限一致性：$100 應等於餘額 × 4%
    expected_loss = round(result.balance * (vest_max_drawdown_pct or 0) / 100.0, 2) \
        if vest_max_drawdown_pct is not None else None
    vest["硬上限一致性"] = {
        "balance_usd": result.balance, "max_drawdown_pct": vest_max_drawdown_pct,
        "expected_max_loss_usd": expected_loss, "given_max_loss_usd": vest_max_loss_usd,
        "passed": expected_loss == vest_max_loss_usd if expected_loss is not None else None,
        "status": "已確認" if expected_loss == vest_max_loss_usd else TO_PROVIDE_NOTE,
    }

    # 本筆風險佔總額度的比例與生存筆數
    share = result.risk_amount / vest_max_loss_usd * 100 if vest_max_loss_usd else 0
    vest["本筆風險 vs 總額度"] = {
        "risk_usd": result.risk_amount, "max_loss_usd": vest_max_loss_usd,
        "share_pct": round(share, 1),
        "remaining_after_one_loss_usd": result.remaining_after_one_loss_usd,
        "max_consecutive_losses_to_blowup": result.max_consecutive_losses_to_blowup,
        "note": f"賠掉本筆後距離爆倉還剩 {result.remaining_after_one_loss_usd:.2f} USD；"
                f"以此風險計，還能承受 {result.max_consecutive_losses_to_blowup} 筆連虧。",
        "status": "已確認規則",
    }
    vest["生存筆數對照表"] = {
        "$5／筆（0.2%）": "20 筆連虧才爆",
        "$10／筆（0.4%，已確認）": "10 筆連虧才爆",
        "$20／筆（0.8%，舊值，已作廢）": "只需 5 筆連虧就爆",
        "status": "計算值（$100 ÷ 單筆風險）",
    }
    vest["每日上限 vs 總額度"] = {
        "daily_limit_usd": daily_loss_limit_usd, "max_loss_usd": vest_max_loss_usd,
        "share_pct": round(daily_loss_limit_usd / vest_max_loss_usd * 100, 1) if vest_max_loss_usd else None,
        "note": "每日 $20 僅為總額度 $100 的 20%，一天最多賠掉總額度的五分之一；"
                "連虧 5 天（每天賠滿 $20）才會觸及總硬上限。",
        "status": "已確認",
    }

    # 若傳入的帳戶類型不是 instant，明確提醒與本次確認不符
    if vest_account_type != "instant":
        warnings.append(
            f"帳戶類型為 {vest_account_type}，與使用者 2026-12-10 確認的 Instant 帳戶不符，"
            "請檢查參數是否正確。"
        )

    result.vest_checks = vest
    result.warnings = warnings
    result.notes = [
        "Vest Instant 帳戶已確認（2026-12-10）：直接購買，不用考核，賺到錢可直接出金；"
        "帳戶 $2,500，總虧損上限 $100（4%），賠滿即帳戶結束。",
        "已確認新風控：單筆 $10（0.4%）、每日上限 $20（0.8%，虧 2 筆即停手）、"
        "總硬上限 $100；1:2 止盈時一筆贏 $20。",
        "舊「連虧 3 筆停手」已被每日 $20 取代（2 筆先停），不再並列兩套衝突的停手規則；"
        "每日最多 10 筆仍為上限，但每日 $20 才是實際 binding 的限制。",
        "舊暫定風控已作廢：單筆 0.8%（$20）、每日 2%（$50）、每週 5%（$125），"
        "不得再用於實盤 sizing。",
        "資金已確認 2,500 USD（2026-12-10 使用者確認）；使用前請再確認最新餘額。",
        "分潤比例約 95%（使用者表示，待在出金畫面核實）；虧損假設全額由使用者承擔"
        "（假設，虧損是否也分攤待核實）。",
        "點差、手續費、資金費率、合約乘數、每日回撤上限：待使用者提供，本程式不假設數字。",
        "計算結果僅為風控試算，不構成交易建議，不保證獲利。",
    ]
    return result

# ---------------------------------------------------------------------------
# 輸出
# ---------------------------------------------------------------------------

def result_to_dict(result: SizingResult) -> dict:
    return asdict(result)


def print_report(result: SizingResult) -> None:
    """印出中文摘要 + JSON。"""
    print("=" * 60)
    print("XAUUSD 部位計算報告（Position Sizing）— Vest Instant 模式")
    print("=" * 60)
    print("平台：Vest Market — Instant 帳戶（已確認：直接購買，不用考核，賺到錢可直接出金）")
    print(f"帳戶：{result.balance} USD｜總虧損上限（硬上限）：${result.vest_max_loss_usd:g}（4%），賠滿即帳戶結束")
    print(f"每日虧損上限：${result.daily_loss_limit_usd:g}（0.8%），虧 {result.losses_to_daily_limit} 筆即停手（已確認）")
    print("資金：已確認 2,500 USD（2026-12-10 使用者確認）；使用前請再確認最新餘額。")
    print(f"單筆風險：${result.risk_usd:.2f}（{result.risk_pct}%）— 已確認 $10（0.4%）")
    print(f"停損距離：{result.stop_loss_distance} USD/oz")
    if result.entry_price is not None:
        print(f"進場價：{result.entry_price} USD/oz（多頭為例；空頭方向相反）")
        print(f"停損價：{result.stop_loss_price} USD/oz｜止盈價：{result.take_profit_price} USD/oz")
    print(f"合約乘數：{result.contract_multiplier}（假設 1 lot = 100 oz；Vest 實際乘數、點差、手續費、資金費率待使用者提供）")
    print("-" * 60)
    print(f"風險金額（本筆可承受虧損）：{result.risk_amount} USD")
    print(f"建議手數：{result.suggested_lots} lot（取整前 {result.raw_lots} lot，向下取整到 0.01 lot，最小 0.01 lot）")
    print(f"每 1 USD 波動的損益：{result.pnl_per_1_usd} USD")
    print(f"止盈距離（1:2）：{result.take_profit_distance} USD/oz｜止盈金額（毛利）：{result.take_profit_amount} USD（一筆贏 $20）")
    print(f"分潤後實拿：約 ${result.net_take_profit_amount:.2f}（毛利 ${result.take_profit_amount:.2f} × {result.profit_split_pct:g}%；使用者表示約 95%，待在出金畫面核實）")
    print(f"虧損承擔：${result.risk_amount:.2f} 全額由使用者承擔（假設，虧損是否也分攤待核實）")
    print(f"距離爆倉還剩：{result.remaining_after_one_loss_usd:.2f} USD（賠掉本筆後，$100 上限還剩這麼多）")
    print(f"還能承受連虧：{result.max_consecutive_losses_to_blowup} 筆（以本筆風險計，賠滿 $100 需要的連虧筆數）")
    print(f"幾筆虧損達每日上限：{result.losses_to_daily_limit} 筆（達 ${result.daily_loss_limit_usd:g} 即停手）")
    print("生存筆數對照：$5／筆 → 20 筆｜$10／筆（已確認）→ 10 筆｜$20／筆（舊值，已作廢）→ 5 筆")
    print("-" * 60)
    print("【上限檢查（已確認數字為準；舊值只作對照，已作廢）】")
    for name, check in result.limit_checks.items():
        if name == "禁止馬丁格爾及無限制攤平":
            print(f"  {name}：{check['rule']}（{check['status']}）")
        elif "old_limit_usd" in check:
            print(f"  {name}：舊上限 ${check['old_limit_usd']:.2f} — {check['status']}。{check['note']}")
        elif "limit_usd" in check and check.get("actual_usd") is not None:
            status = "通過" if check["passed"] else "超限"
            print(f"  {name}：{status}（{check}）")
        else:
            print(f"  {name}：{check}")
    print()
    print("【Vest Instant 帳戶規則檢查（已確認事實，2026-12-10）】")
    for name, check in result.vest_checks.items():
        print(f"  {name}：{check}")
    if result.warnings:
        print()
        print("【警告】")
        for warning in result.warnings:
            print(f"  ⚠ {warning}")
    else:
        print()
        print("【警告】無（但未提供的累計數據無法檢查，請自行確認當日狀態與 Vest 帳戶規則）")
    print()
    for note in result.notes:
        print(f"註：{note}")
    print("=" * 60)
    print(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="XAUUSD 部位計算器（Vest Market Instant 模式）：依餘額、停損距離與合約規格計算手數，"
                    "並做 Vest $100 硬上限與每日 $20 上限檢查。預設單筆風險 $10（0.4%，已確認）。")
    parser.add_argument("--balance", type=float, default=DEFAULT_BALANCE_EXAMPLE,
                        help="帳戶餘額（USD），預設 2500（2026-12-10 使用者確認；使用前請再確認最新餘額）")
    parser.add_argument("--risk-usd", type=float, default=DEFAULT_RISK_USD,
                        help="單筆風險金額（USD），預設 10（即 0.4%，已確認）。")
    parser.add_argument("--risk-pct", type=float, default=None,
                        help="單筆風險 %（選填；若提供則以 % 換算，覆寫 --risk-usd。舊值 0.8% 已作廢，僅供對照。）")
    parser.add_argument("--sl", type=float, default=DEFAULT_SL_EXAMPLE,
                        dest="stop_loss", help="停損距離（USD/oz），預設 5")
    parser.add_argument("--entry", type=float, default=None,
                        help="進場價（USD/oz，選填；提供時會計算停損價與止盈價，多頭為例）")
    parser.add_argument("--multiplier", type=float, default=DEFAULT_CONTRACT_MULTIPLIER,
                        help="合約乘數（1 USD 移動對 1 lot 的損益），預設 100（假設，待使用者提供 Vest 實際規格）")
    parser.add_argument("--rr", type=float, default=2.0, help="目標盈虧比，預設 2.0（即 1:2）")
    parser.add_argument("--daily-loss-usd", type=float, default=None,
                        help="今日累計虧損（USD，選填，供每日 $20 上限檢查）")
    parser.add_argument("--trades-today", type=int, default=None, help="今日已交易筆數（選填）")
    parser.add_argument("--vest-account-type", choices=list(VEST_ACCOUNT_TYPES),
                        default=VEST_ACCOUNT_TYPE_CONFIRMED,
                        help="Vest 帳戶類型：instant / 1-step / unknown（預設 instant，已確認）")
    parser.add_argument("--vest-max-drawdown-pct", type=float, default=VEST_MAX_DRAWDOWN_PCT,
                        help="Vest 總回撤上限 %，預設 4.0（$100 / $2,500，已確認）")
    parser.add_argument("--vest-max-loss-usd", type=float, default=VEST_MAX_LOSS_USD,
                        help="Vest 總虧損上限（USD，硬上限），預設 100（已確認；賠滿即帳戶結束）")
    parser.add_argument("--vest-daily-drawdown-pct", type=float, default=None,
                        help="Vest 每日回撤上限 %（待使用者提供；未提供時為待確認）")
    parser.add_argument("--daily-loss-limit-usd", type=float, default=DEFAULT_DAILY_LOSS_USD,
                        help="每日虧損上限（USD），預設 20（已確認；虧 2 筆即停手）。舊 2%／$50 已作廢。")
    parser.add_argument("--profit-split-pct", type=float, default=95.0,
                        help="分潤比例 %（歸使用者），預設 95（使用者表示約 95%，待在出金畫面核實；非官方確認數字）。")
    args = parser.parse_args(argv)

    try:
        result = calculate_position_size(
            balance=args.balance, risk_pct=args.risk_pct, risk_usd=args.risk_usd,
            stop_loss_distance=args.stop_loss, entry_price=args.entry,
            contract_multiplier=args.multiplier, reward_risk_ratio=args.rr,
            vest_max_loss_usd=args.vest_max_loss_usd,
            daily_loss_limit_usd=args.daily_loss_limit_usd,
            profit_split_pct=args.profit_split_pct)
    except ValueError as exc:
        print(f"輸入錯誤：{exc}", file=sys.stderr)
        return 2

    result = check_limits(result,
                          daily_loss_usd=args.daily_loss_usd,
                          trades_today=args.trades_today)
    try:
        result = check_vest_rules(result, vest_account_type=args.vest_account_type,
                                  vest_max_drawdown_pct=args.vest_max_drawdown_pct,
                                  vest_max_loss_usd=args.vest_max_loss_usd,
                                  vest_daily_drawdown_pct=args.vest_daily_drawdown_pct,
                                  daily_loss_limit_usd=args.daily_loss_limit_usd)
    except ValueError as exc:
        print(f"輸入錯誤：{exc}", file=sys.stderr)
        return 2
    print_report(result)
    return 1 if result.warnings else 0


if __name__ == "__main__":
    raise SystemExit(main())
