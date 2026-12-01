# R3-A1 真实接力逐轮叙述

发言顺序（speak_order）：
- 用户（真实 E2E）（user，speak_order=0）
- doubao seed 对话（speaker，speak_order=1）
- xing free 对话（speaker，speak_order=2）

接力轮次（按投递顺序）：
每棒 = 上一发言者完成（数据库 completed）→ 控制器按 speak_order 选下一个非 user 成员；禁止自触发；单发言者群组不接力。
第 1 棒：doubao seed 对话 → xing free 对话（speaker，speak_order=2），chain_depth=1，状态=completed
第 2 棒：xing free 对话 → doubao seed 对话（speaker，speak_order=1），chain_depth=2，状态=completed
第 3 棒：doubao seed 对话 → xing free 对话（speaker，speak_order=2），chain_depth=3，状态=completed
第 4 棒：xing free 对话 → doubao seed 对话（speaker，speak_order=1），chain_depth=4，状态=completed
第 5 棒：doubao seed 对话 → xing free 对话（speaker，speak_order=2），chain_depth=5，状态=completed
第 6 棒：用户（真实 E2E） → doubao seed 对话（speaker，speak_order=1），chain_depth=1，状态=completed
第 7 棒：xing free 对话 → doubao seed 对话（speaker，speak_order=1），chain_depth=6，状态=failed
第 8 棒：用户（真实 E2E） → xing free 对话（speaker，speak_order=2），chain_depth=1，状态=completed
第 9 棒：用户（真实 E2E） → doubao seed 对话（speaker，speak_order=1），chain_depth=1，状态=failed
第 10 棒：doubao seed 对话 → xing free 对话（speaker，speak_order=2），chain_depth=2，状态=failed