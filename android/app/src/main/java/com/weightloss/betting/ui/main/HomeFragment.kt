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
import com.weightloss.betting.R
import com.weightloss.betting.data.local.entity.OfflineCheckInEntity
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
import kotlinx.coroutines.flow.collectLatest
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
    private var localCheckIns = emptyList<OfflineCheckInEntity>()
    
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
        viewLifecycleOwner.lifecycleScope.launch {
            val userId = tokenManager.getUserId() ?: return@launch
            checkInRepository.observeOfflineCheckIns(userId).collectLatest { entries ->
                val currentBinding = _binding ?: return@collectLatest
                localCheckIns = if (tokenManager.getUserId() == userId) {
                    entries.filterNot { it.syncStatus == "synced" }
                } else emptyList()
                val pending = localCheckIns.count { it.syncStatus in listOf("pending", "syncing", "failed") }
                val rejected = localCheckIns.count { it.syncStatus == "rejected" }
                currentBinding.layoutLocalCheckIns.visibility = if (localCheckIns.isEmpty()) View.GONE else View.VISIBLE
                currentBinding.tvLocalCheckIns.text = listOfNotNull(
                    getString(R.string.checkin_local_pending_count, pending).takeIf { pending > 0 },
                    getString(R.string.checkin_local_rejected_count, rejected).takeIf { rejected > 0 }
                ).joinToString("；")
            }
        }
    }
    
    private fun setupListeners() {
        binding.btnLocalCheckIns.setOnClickListener { showLocalCheckIns() }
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
    
    private fun showLocalCheckIns() {
        viewLifecycleOwner.lifecycleScope.launch {
            val userId = tokenManager.getUserId() ?: return@launch
            val records = localCheckIns.filter { it.userId == userId }
            if (records.isEmpty()) return@launch
            val dateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)
            val summary = records.joinToString("\n\n") { record ->
                val status = when (record.syncStatus) {
                    "rejected" -> getString(R.string.checkin_local_rejected_reason,
                        record.errorMessage ?: getString(R.string.checkin_local_unknown_rejection))
                    "failed" -> getString(R.string.checkin_local_retryable)
                    "syncing" -> getString(R.string.checkin_local_syncing)
                    else -> getString(R.string.checkin_local_waiting)
                }
                getString(R.string.checkin_local_record, dateFormat.format(record.checkInDate), record.weight, status)
            }
            val dialog = AlertDialog.Builder(requireContext())
                .setTitle(R.string.checkin_local_title)
                .setMessage(summary)
                .setNegativeButton(android.R.string.cancel, null)
            if (records.any { it.syncStatus in listOf("pending", "failed") }) {
                dialog.setPositiveButton(R.string.checkin_local_retry) { _, _ ->
                    viewLifecycleOwner.lifecycleScope.launch {
                        if (tokenManager.getUserId() != userId) return@launch
                        val result = checkInRepository.syncOfflineCheckIns()
                        Toast.makeText(context, result.message, Toast.LENGTH_LONG).show()
                    }
                }
            }
            dialog.show()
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
                    "钱包余额：¥%.2f".format(result.data.availableBalance)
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
        localCheckIns = emptyList()
        _binding = null
    }
}
