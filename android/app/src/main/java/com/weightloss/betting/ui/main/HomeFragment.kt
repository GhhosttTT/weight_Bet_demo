package com.weightloss.betting.ui.main

import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.weightloss.betting.data.remote.NetworkResult
import com.weightloss.betting.data.remote.TokenManager
import com.weightloss.betting.data.model.BettingPlan
import com.weightloss.betting.data.repository.BettingPlanRepository
import com.weightloss.betting.data.repository.CheckInRepository
import com.weightloss.betting.databinding.FragmentHomeBinding
import com.weightloss.betting.ui.checkin.CheckInActivity
import com.weightloss.betting.ui.plan.CreatePlanActivity
import com.weightloss.betting.ui.plan.PlanListActivity
import com.weightloss.betting.data.repository.UserRepository
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import javax.inject.Inject

@AndroidEntryPoint
class HomeFragment : Fragment() {
    
    @Inject
    lateinit var bettingPlanRepository: BettingPlanRepository
    
    @Inject
    lateinit var tokenManager: TokenManager

    @Inject
    lateinit var userRepository: UserRepository

    @Inject
    lateinit var checkInRepository: CheckInRepository
    
    private var _binding: FragmentHomeBinding? = null
    private val binding get() = _binding!!
    
    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentHomeBinding.inflate(inflater, container, false)
        return binding.root
    }
    
    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        setupListeners()
    }
    
    private fun setupListeners() {
        binding.btnCreatePlan.setOnClickListener {
            startActivity(Intent(requireContext(), CreatePlanActivity::class.java))
        }

        binding.btnMyPlans.setOnClickListener {
            startActivity(Intent(requireContext(), PlanListActivity::class.java))
        }
        
        binding.btnCheckIn.setOnClickListener {
            checkIn()
        }
    }
    
    private fun checkIn() {
        viewLifecycleOwner.lifecycleScope.launch {
            val userId = tokenManager.getUserId()
            if (userId.isNullOrBlank()) {
                Toast.makeText(requireContext(), "请先登录", Toast.LENGTH_SHORT).show()
                return@launch
            }

            when (val plansResult = bettingPlanRepository.getUserPlans(userId, "active", forceRefresh = true)) {
                is NetworkResult.Success -> {
                    val today = Date()
                    val activePlans = plansResult.data.filter { plan ->
                        plan.status == "active" &&
                            !today.before(plan.startDate) &&
                            !today.after(plan.endDate)
                    }
                    if (activePlans.isEmpty()) {
                        Toast.makeText(requireContext(), "您当前没有在计划期间内的可打卡计划", Toast.LENGTH_LONG).show()
                        return@launch
                    }

                    val todayKey = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(today)
                    val availablePlans = mutableListOf<BettingPlan>()
                    for (plan in activePlans) {
                        when (val historyResult = checkInRepository.getCheckInHistory(plan.id, userId, forceRefresh = true)) {
                            is NetworkResult.Success -> {
                                val checkedInToday = historyResult.data.any { checkIn ->
                                    checkIn.userId == userId &&
                                        SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(checkIn.checkInDate) == todayKey
                                }
                                if (!checkedInToday) availablePlans += plan
                            }
                            is NetworkResult.Error -> {
                                Toast.makeText(requireContext(), "打卡状态加载失败，请检查网络后重试", Toast.LENGTH_LONG).show()
                                return@launch
                            }
                            else -> Unit
                        }
                    }

                    when {
                        availablePlans.isEmpty() -> Toast.makeText(
                            requireContext(),
                            "今天已完成所有计划的打卡",
                            Toast.LENGTH_LONG
                        ).show()
                        availablePlans.size == 1 -> openCheckIn(availablePlans.first().id)
                        else -> showPlanSelection(availablePlans)
                    }
                }
                is NetworkResult.Error -> Toast.makeText(
                    requireContext(),
                    "获取计划失败：${plansResult.exception.message ?: "请稍后重试"}",
                    Toast.LENGTH_LONG
                ).show()
                else -> Unit
            }
        }
    }

    private fun showPlanSelection(plans: List<BettingPlan>) {
        var selectedIndex = 0
        val labels = plans.map { plan ->
            plan.description?.takeIf { it.isNotBlank() } ?: "计划 ${plan.id.take(8)}"
        }.toTypedArray()
        AlertDialog.Builder(requireContext())
            .setTitle("选择计划")
            .setSingleChoiceItems(labels, 0) { _, which -> selectedIndex = which }
            .setNegativeButton("取消", null)
            .setPositiveButton("开始打卡") { _, _ -> openCheckIn(plans[selectedIndex].id) }
            .show()
    }

    private fun openCheckIn(planId: String) {
        startActivity(Intent(requireContext(), CheckInActivity::class.java).apply {
            putExtra("PLAN_ID", planId)
        })
    }
    
    private fun loadStatistics() {
        viewLifecycleOwner.lifecycleScope.launch {
            val userId = tokenManager.getUserId()
            if (userId != null) {
                when (val result = bettingPlanRepository.getUserStatistics(userId)) {
                    is NetworkResult.Success -> {
                        val stats = result.data
                        binding.tvCheckInStats.text = "进行中的计划：${stats.activePlansCount}"
                        loadBalance(userId)
                    }
                    is NetworkResult.Error -> {
                        binding.tvCheckInStats.text = "进行中的计划：--"
                        binding.tvBalance.text = "钱包余额：--"
                    }
                    else -> {}
                }
            } else {
                binding.tvCheckInStats.text = "进行中的计划：--"
                binding.tvBalance.text = "钱包余额：--"
            }
        }
    }

    private fun loadBalance(userId: String) {
        viewLifecycleOwner.lifecycleScope.launch {
            when (val result = userRepository.getBalance(userId)) {
                is NetworkResult.Success -> binding.tvBalance.text =
                    if (com.weightloss.betting.BuildConfig.BUILD_TYPE == "preview") {
                        "模拟余额：%.2f".format(result.data.availableBalance)
                    } else {
                        "钱包余额：¥%.2f".format(result.data.availableBalance)
                    }
                is NetworkResult.Error -> binding.tvBalance.text = "钱包余额：--"
                else -> Unit
            }
        }
    }
    
    override fun onResume() {
        super.onResume()
        // 首次进入和返回首页时统一在此刷新，避免重复请求。
        loadStatistics()
    }
    
    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
